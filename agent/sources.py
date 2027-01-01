"""Opt-in collectors for the P4-A quota dashboard. Export numeric aggregates only."""

import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from zoneinfo import ZoneInfo


STALE_SECONDS = 600
CODEX_TIMEOUT = 8
MAX_LINE = 256 * 1024
PLANS = {"openai": "Codex", "anthropic": "Claude Code", "google": "Gemini API"}


def _directory():
    path = Path(os.environ.get("P4_QUOTA_DIR") or Path.home() / ".p4-ai-quota")
    if not path.is_absolute():
        raise ValueError("absolute data directory required")
    return path


def _load(path):
    try:
        with path.open("rb") as f:
            raw = f.read(65537)
    except FileNotFoundError:
        return None
    if len(raw) > 65536:
        raise ValueError("oversized aggregate")
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("expected an object")
    return data


def _int(n, minimum=0, maximum=0xffffffff):
    if type(n) is not int or not minimum <= n <= maximum:
        raise ValueError("invalid integer")
    return n


def _number(n, maximum):
    if type(n) not in (int, float) or not 0 <= n <= maximum:
        raise ValueError("invalid number")
    return n


def _percent(n):
    return int(_number(n, 100) + 0.5)


def _meter(label, used, reset=0, value=""):
    return {"label": label, "used": used, "reset": _int(reset), "value": value}


def _empty(provider, status="missing", message="未配置"):
    return {"id": provider, "plan": PLANS[provider], "status": status,
            "updated": 0, "message": message, "meters": []}


def _card(provider, now, updated, meters, message=""):
    _int(updated, 1, now)
    if not meters:
        return _empty(provider, message="暂无额度数据")
    valid = [m for m in meters if not m["reset"] or m["reset"] > now]
    stale = now - updated > STALE_SECONDS or not valid
    return {"id": provider, "plan": PLANS[provider], "status": "stale" if stale else "live",
            "updated": updated, "message": "数据已过期" if stale else message,
            "meters": valid or meters}


def _rpc(proc, message, wait_for=None):
    proc.stdin.write(json.dumps(message).encode("ascii") + b"\n")
    proc.stdin.flush()
    if wait_for is None:
        return
    # Ignore unrelated notifications. Never log a response or an RPC error.
    for _ in range(64):
        line = proc.stdout.readline(MAX_LINE + 1)
        if not line or len(line) > MAX_LINE:
            break
        reply = json.loads(line)
        if "method" not in reply and reply.get("id") == wait_for:
            return reply["result"]
    raise ValueError("no RPC response")


def _shutdown(proc):
    try:
        proc.stdin.close()  # EOF allows a clean app-server shutdown.
    except OSError:
        pass
    try:
        proc.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        # npm launchers can have a separate native child using the same pipes.
        try:
            if os.name == "nt":
                taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
                subprocess.run([str(taskkill), "/T", "/F", "/PID", str(proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=2, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=2)
    finally:
        proc.stdout.close()


def _codex_limits(executable):
    proc = subprocess.Popen(
        [executable, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, bufsize=0, start_new_session=os.name != "nt",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    results = []

    def exchange():
        try:
            info = {"name": "p4_ai_quota", "title": "P4 AI Quota", "version": "1.0.0"}
            _rpc(proc, {"method": "initialize", "id": 1, "params": {"clientInfo": info}}, 1)
            _rpc(proc, {"method": "initialized", "params": {}})
            results.append(_rpc(proc, {"method": "account/rateLimits/read", "id": 2}, 2))
        except Exception:
            # An absent result signals failure without retaining CLI diagnostics.
            pass

    worker = threading.Thread(target=exchange, daemon=True)
    try:
        worker.start()
        worker.join(CODEX_TIMEOUT)
        if worker.is_alive() or not results:
            raise ValueError("Codex unavailable")
        return results[0]
    finally:
        _shutdown(proc)
        worker.join(0.5)


def _codex(now):
    configured = os.environ.get("P4_QUOTA_CODEX")
    if configured == "off":
        return _empty("openai", message="未启用 Codex")
    executable = configured or shutil.which("codex")
    if not executable:
        return _empty("openai", message="未找到 Codex CLI")
    if not Path(executable).is_absolute():
        raise ValueError("absolute path required")
    reply = _codex_limits(executable)
    limits = (reply.get("rateLimitsByLimitId") or {}).get("codex") or reply.get("rateLimits") or {}
    if limits.get("limitId") not in (None, "codex"):
        return _empty("openai", message="暂无 Codex 额度")
    meters = []
    for key, label in (("primary", "主窗口"), ("secondary", "次窗口")):
        data = limits.get(key)
        if data is None:
            continue
        n = data.get("windowDurationMins")
        if n is not None:
            _int(n, 1)
            if n == 10080:
                label = "每周"
            elif n % 60 == 0:
                label = f"{n // 60} 小时窗口"
            else:
                label = f"{n} 分钟窗口"
        reset = data.get("resetsAt")
        meters.append(_meter(label, _percent(data["usedPercent"]), 0 if reset is None else reset))
    return _card("openai", now, now, meters)


CLAUDE_WINDOWS = (("five_hour", "5 小时窗口", "5h"), ("seven_day", "每周", "7d"))


def _claude_windows(limits):
    return {k: {"used_percentage": _percent(limits[k]["used_percentage"]),
                "resets_at": _int(limits[k].get("resets_at", 0))}
            for k, _, _ in CLAUDE_WINDOWS if limits.get(k) is not None}


def capture_claude(stream, now):
    """Read Claude Code's statusLine stdin. Never persist arbitrary stdin fields."""
    raw = stream.read(MAX_LINE + 1)
    if len(raw) > MAX_LINE:
        raise ValueError("oversized statusLine")
    safe = _claude_windows(json.loads(raw).get("rate_limits") or {})
    directory = _directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8", delete=False)
    try:
        with temp:
            json.dump({"updated": now, "rate_limits": safe}, temp)
        os.replace(temp.name, directory / "claude.json")
    finally:
        Path(temp.name).unlink(missing_ok=True)
    parts = [f"{name} {100 - safe[k]['used_percentage']}%" for k, _, name in CLAUDE_WINDOWS
             if k in safe and not 0 < safe[k]["resets_at"] <= now]
    return "Claude remaining " + " | ".join(parts) if parts else "Claude quota unavailable"


def _claude(now):
    data = _load(_directory() / "claude.json")
    if data is None:
        return _empty("anthropic", message="等待 Claude Code 数据")
    safe = _claude_windows(data["rate_limits"])
    meters = [_meter(label, safe[k]["used_percentage"], safe[k]["resets_at"])
              for k, label, _ in CLAUDE_WINDOWS if k in safe]
    return _card("anthropic", now, data["updated"], meters)


def _add_cost(card, cost, now):
    # An invalid optional cost must never hide a valid quota window.
    if cost is None or card["status"] != "live":
        return
    updated = _int(cost["updated"], 1, now)
    reset = _int(cost.get("reset", 0))
    if now - updated > STALE_SECONDS or 0 < reset <= now:
        return
    amount = _number(cost["usd"], 1e12)
    value, used = "$%.2f" % amount, -1
    if "budget" in cost:
        limit = _number(cost["budget"], 1e12)
        if limit < 0.01:
            raise ValueError("invalid budget")
        value += " / $%.2f" % limit
        used = _percent(min(100, amount * 100 / limit))
    card["meters"].append(_meter("本月 API 花费", used, reset, value))
    card["updated"] = min(card["updated"], updated)


def _monitoring(config, now):
    project = config["project"]
    limit = _int(config["limit"], 1)
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        raise ValueError("invalid project")
    from google.cloud import monitoring_v3

    end = datetime.fromtimestamp(now, ZoneInfo("America/Los_Angeles"))
    start = end.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
    filters = ('metric.type = "serviceruntime.googleapis.com/api/request_count"'
               ' AND resource.type = "consumed_api"'
               ' AND resource.labels.service = "generativelanguage.googleapis.com"'
               f' AND resource.labels.project_id = "{project}"')
    request = {"name": "projects/" + project, "filter": filters,
               "interval": {"start_time": start, "end_time": end},
               "view": monitoring_v3.ListTimeSeriesRequest.TimeSeriesView.FULL}
    count = latest = 0
    # DELTA/INT64 reports completed requests, including unsuccessful responses.
    with monitoring_v3.MetricServiceClient() as client:
        for series in client.list_time_series(request=request, retry=None, timeout=5):
            for point in series.points:
                latest = max(latest, int(point.interval.end_time.timestamp()))
                count += _int(point.value.int64_value)
    if not latest:
        return None
    return {"updated": latest, "used": count, "limit": limit,
            "reset": int((start + timedelta(days=1)).timestamp())}


def _google(now, usage):
    config = _load(_directory() / "monitoring.json")
    if config is not None:
        data = _monitoring(config, now)
        if data is None:
            return _empty("google", message="监控无样本")
        label, message = "今日请求估算", "项目请求估算，按自定上限"
    else:
        if usage is None:
            return _empty("google", "error", "请求汇总格式错误")
        data = usage.get("google")
        if data is None:
            return _empty("google", message="等待请求汇总")
        label, message = "今日请求", "本地汇总，按自定上限"
    count, limit = _int(data["used"]), _int(data["limit"], 1)
    used = _percent(min(100, count * 100 / limit))
    meter = _meter(label, used, data.get("reset", 0), f"{count} / {limit}")
    return _card("google", now, data["updated"], [meter], message)


def collect(now: int) -> list[dict]:
    """Return isolated provider snapshots, without exposing raw source errors."""
    _int(now, 1)
    try:
        usage = _load(_directory() / "usage.json") or {}
    except Exception:
        usage = None
    results = []
    for provider, reader in (("openai", _codex), ("anthropic", _claude),
                             ("google", lambda t: _google(t, usage))):
        try:
            card = reader(now)
        except Exception:
            card = _empty(provider, "error", "采集失败，请检查电脑端设置")
        if provider != "google" and usage:
            try:
                _add_cost(card, usage.get(provider), now)
            except (TypeError, KeyError, ValueError, AttributeError):
                pass
        results.append(card)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import Claude Code statusLine from stdin")
    parser.add_argument("provider", choices=("claude",))
    parser.parse_args()
    try:
        print(capture_claude(sys.stdin.buffer, int(time.time())))
    except Exception:
        print("Claude quota unavailable")
        sys.exit(1)
