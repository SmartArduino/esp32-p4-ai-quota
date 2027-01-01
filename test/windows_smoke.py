"""Test a Windows companion build with local fixtures and a loopback server.

Run: python test/windows_smoke.py path/to/companion.exe
The Python desktop entry point can also be used before freezing.
"""

import argparse
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time


HOST = "TEST-PC"
LOOPBACK = "127.0.0.1"


@contextmanager
def launch(command, env, *args):
    # Keep the PyInstaller bootloader and its worker in a new process group.
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    proc = subprocess.Popen([*command, *args], env=env, cwd=env["P4_QUOTA_DIR"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, creationflags=flags)
    with proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                try:
                    proc.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
                    proc.wait(timeout=8)
                except (OSError, subprocess.TimeoutExpired):
                    # Non-interactive runners may not have a shared console.
                    if os.name == "nt" and proc.poll() is None:
                        taskkill = Path(env["SystemRoot"]) / "System32" / "taskkill.exe"
                        subprocess.run([taskkill, "/PID", str(proc.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, timeout=10)
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=5)


def read_board(raw, demo):
    assert len(raw.rstrip(b"\r\n")) <= 4096
    data = json.loads(raw.decode("utf-8"))
    assert data["version"] == 1 and data["host"] == HOST and data["demo"] is demo
    cards = data["providers"]
    assert [c["id"] for c in cards] == ["openai", "anthropic", "google"]
    if demo:
        assert [100 - c["meters"][0]["used"] for c in cards] == [66, 13, 82]
    return cards


def get(port, path):
    client = http.client.HTTPConnection(LOOPBACK, port, timeout=3)
    try:
        client.request("GET", path)
        response = client.getresponse()
        raw = response.read()
        assert response.status == 200 and response.getheader("Cache-Control") == "no-store"
        assert response.getheader("Content-Length") == str(len(raw))
        read_board(raw, True)
    finally:
        client.close()


def check_http(command, env):
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        port = sock.getsockname()[1]
    with launch(command, env, "--demo", "--host-name", HOST, "--port", str(port)) as proc:
        deadline = time.monotonic() + 45
        while True:
            if proc.poll() is not None:
                raise RuntimeError(f"Server exited before startup (code {proc.returncode})")
            try:
                get(port, "/board")
                break
            except ConnectionRefusedError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Companion did not start in 45 seconds")
                time.sleep(0.1)
        get(port, "/refresh")
        assert proc.poll() is None
    with socket.socket() as sock:
        sock.settimeout(2)
        assert sock.connect_ex((LOOPBACK, port)) != 0, "Server still listening after shutdown"
    print("PASS loopback /board, /refresh and shutdown")


def smoke(command, directory):
    env = dict(os.environ, P4_QUOTA_DIR=str(directory), P4_QUOTA_CODEX="off",
               PYTHONDONTWRITEBYTECODE="1", TMP=str(directory), TEMP=str(directory))

    def run(*args, stdin=b""):
        with launch(command, env, *args) as proc:
            stdout, stderr = proc.communicate(input=stdin, timeout=45)
            if proc.returncode:
                raise RuntimeError(f"{args[0]} failed ({proc.returncode}): {stderr[-500:]!r}")
            return stdout

    def once(*args):
        return read_board(run(*args, "--host-name", HOST, "--once"), args[0] == "--demo")

    once("--demo")
    path = directory / "额度 汇总.json"
    record = {"id": "openai", "status": "live", "updated": int(time.time()),
              "meters": [{"label": "每周", "used": 27}]}
    path.write_text(json.dumps({"providers": [record]}, ensure_ascii=False), encoding="utf-8")
    imported = once("--file", str(path))
    assert imported[0]["meters"][0]["label"] == "每周"
    assert imported[0]["meters"][0]["used"] == 27
    assert [c["status"] for c in imported] == ["live", "missing", "missing"]
    print("PASS --demo and --file with a Unicode path")

    limits = {"five_hour": {"used_percentage": 31, "resets_at": int(time.time()) + 3600}}
    status = {"rate_limits": limits, "session_id": "NOT_FOR_EXPORT"}
    output = run("claude", stdin=json.dumps(status).encode())
    assert b"69%" in output and b"NOT_FOR_EXPORT" not in output
    saved = json.loads((directory / "claude.json").read_bytes())
    assert set(saved) == {"updated", "rate_limits"} and saved["rate_limits"] == limits
    usage = {"google": {"updated": int(time.time()), "used": 18, "limit": 60}}
    (directory / "usage.json").write_text(json.dumps(usage), encoding="utf-8")
    live = once("--live")
    assert [c["status"] for c in live] == ["missing", "live", "live"]
    assert [c["meters"][0]["used"] for c in live[1:]] == [31, 30]
    print("PASS claude and --live using synthetic local aggregates")
    check_http(command, env)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    exe = parser.parse_args().executable.resolve(strict=True)
    if not __debug__:
        parser.error("Run without -O so verification is enabled")
    argv = [sys.executable, "-B", str(exe)] if exe.suffix.lower() == ".py" else [str(exe)]
    with tempfile.TemporaryDirectory(prefix="p4-quota-smoke-") as folder:
        smoke(argv, Path(folder))
