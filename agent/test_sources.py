"""Offline tests. Neither a real Codex process nor a cloud client is started."""

from datetime import datetime, timezone, timedelta
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

if __package__:
    from . import sources as src
    from .ai_quota_agent import encode_board
else:
    import sources as src
    from ai_quota_agent import encode_board


NOW = 1770000000


class SourcesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        env = patch.dict(os.environ, P4_QUOTA_DIR=temp.name, P4_QUOTA_CODEX="off")
        env.start()
        self.addCleanup(env.stop)
        cli = patch.object(subprocess, "Popen")
        self.popen = cli.start()
        self.addCleanup(cli.stop)

    def usage(self, **values):
        (self.base / "usage.json").write_text(json.dumps(values), encoding="utf-8")

    def claude(self, **windows):
        data = {"session_id": "PRIVATE", "rate_limits": windows}
        return src.capture_claude(io.BytesIO(json.dumps(data).encode()), NOW)

    def codex(self, **reply):
        os.environ["P4_QUOTA_CODEX"] = str(self.base / "codex")
        proc = self.popen.return_value
        proc.stdin = Mock()
        lines = [{"id": 1, "result": {}}, {"method": "notification"},
                 {"id": 2, **reply}]
        proc.stdout = io.BytesIO(b"\n".join(json.dumps(x).encode() for x in lines) + b"\n")
        return proc

    def test_unconfigured(self):
        cards = src.collect(NOW)
        self.assertEqual([c["id"] for c in cards], ["openai", "anthropic", "google"])
        self.assertTrue(all(c["status"] == "missing" and c["updated"] == 0 for c in cards))
        self.popen.assert_not_called()

    def test_wire_and_rpc(self):
        codex = {"limitId": "codex", "limitName": "PRIVATE",
                 "primary": {"usedPercent": 34, "windowDurationMins": 300, "resetsAt": NOW+15},
                 "secondary": {"usedPercent": 61, "windowDurationMins": 10080}}
        proc = self.codex(result={"rateLimitsByLimitId": {"codex": codex}, "rateLimits": {}})
        self.claude(five_hour={"used_percentage": 86.6}, seven_day={"used_percentage": 42})
        self.usage(google={"used": 176, "limit": 1000, "updated": NOW},
                   openai={"updated": NOW-3, "usd": 12.4, "budget": 50},
                   anthropic={"updated": NOW, "usd": 86.12, "note": "PRIVATE"})
        payload = encode_board("test", src.collect(NOW), NOW)
        self.assertNotIn(b"PRIVATE", payload)
        cards = json.loads(payload)["providers"]
        self.assertTrue(all(c["status"] == "live" for c in cards))
        self.assertEqual([c["meters"][0]["used"] for c in cards], [34, 87, 18])
        self.assertEqual(cards[0]["updated"], NOW-3)
        self.assertEqual([m["label"] for m in cards[0]["meters"]],
                         ["5 小时窗口", "每周", "本月 API 花费"])
        self.assertEqual(cards[0]["meters"][2]["used"], 25)
        self.assertEqual(cards[1]["meters"][2]["used"], -1)
        self.assertEqual(cards[1]["meters"][2]["value"], "$86.12")
        self.assertEqual(cards[2]["meters"][0]["value"], "176 / 1000")
        requests = [json.loads(c.args[0]) for c in proc.stdin.write.call_args_list]
        self.assertEqual([r["method"] for r in requests],
                         ["initialize", "initialized", "account/rateLimits/read"])
        proc.stdin.close.assert_called_once()
        proc.wait.assert_called_once()
        self.assertTrue(proc.stdout.closed)

    def test_codex_windows_and_cost_expiry(self):
        self.codex(result={"rateLimits": {
            "primary": {"usedPercent": 20, "resetsAt": NOW},
            "secondary": {"usedPercent": 50, "windowDurationMins": 15, "resetsAt": None}}})
        self.usage(openai={"updated": NOW-601, "usd": 42})
        card = src.collect(NOW)[0]
        self.assertEqual([m["label"] for m in card["meters"]], ["15 分钟窗口"])
        self.assertEqual(card["status"], "live")

    def test_codex_error_is_redacted(self):
        self.codex(error={"message": "PRIVATE"})
        self.usage(google={"updated": NOW, "used": 2, "limit": 1})
        cards = src.collect(NOW)
        self.assertEqual(cards[0]["status"], "error")
        self.assertNotIn("PRIVATE", str(cards))
        self.assertEqual(cards[2]["meters"][0]["used"], 100)

    def test_codex_timeout_stops_child(self):
        proc = self.codex()
        release = threading.Event()
        proc.stdout = Mock()
        proc.stdout.readline.side_effect = lambda size: release.wait(1) and b""
        proc.stdin.close.side_effect = release.set
        proc.pid = 12345
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired("mock", 0.1), 0]
        with patch.object(src, "CODEX_TIMEOUT", 0.02), patch.object(subprocess, "run"), \
                patch.object(os, "killpg", create=True):
            self.assertEqual(src.collect(NOW)[0]["status"], "error")
        proc.kill.assert_called_once()
        proc.stdout.close.assert_called_once()

    def test_statusline_minimal_export_and_expiry(self):
        output = self.claude(seven_day={"used_percentage": 12.5, "resets_at": NOW+650,
                                        "extra": "PRIVATE"}, unknown={"private": "PRIVATE"})
        self.assertEqual(output, "Claude remaining 7d 87%")
        snapshot = json.loads((self.base / "claude.json").read_bytes())
        self.assertEqual(snapshot, {"updated": NOW, "rate_limits": {
            "seven_day": {"used_percentage": 13, "resets_at": NOW+650}}})
        self.assertEqual(src.collect(NOW+600)[1]["status"], "live")
        self.assertEqual(src.collect(NOW+601)[1]["status"], "stale")
        self.claude(five_hour={"used_percentage": 40, "resets_at": NOW})
        self.assertEqual(src.collect(NOW)[1]["status"], "stale")
        self.claude()
        self.assertEqual(src.collect(NOW)[1]["status"], "missing")

    def test_malformed_and_future_samples(self):
        self.claude(five_hour={"used_percentage": 10})
        for invalid in (True, -1, 1.2, "PRIVATE", float("nan")):
            self.usage(google={"updated": NOW, "used": invalid, "limit": 3},
                       anthropic={"updated": NOW, "usd": 7, "budget": 0})
            _, anthropic, google = src.collect(NOW)
            self.assertEqual(google["status"], "error")
            self.assertEqual(len(anthropic["meters"]), 1)
        self.usage(google={"updated": NOW+1, "used": 1, "limit": 3})
        self.assertEqual(src.collect(NOW)[2]["status"], "error")
        (self.base / "usage.json").write_text("{", encoding="utf-8")
        self.assertEqual(src.collect(NOW)[2]["status"], "error")
        self.assertEqual(src.collect(NOW)[1]["status"], "live")

    def test_monitoring_opt_in_delta_sum_and_freshness(self):
        cloud = MagicMock()
        client = cloud.monitoring_v3.MetricServiceClient.return_value.__enter__.return_value
        def point(count, seconds):
            end = datetime.fromtimestamp(NOW-seconds, timezone.utc)
            return SimpleNamespace(interval=SimpleNamespace(end_time=end),
                                   value=SimpleNamespace(int64_value=count))

        client.list_time_series.return_value = [SimpleNamespace(points=[point(3, 50), point(1, 90)]),
                                                SimpleNamespace(points=[point(2, 100)])]
        config = self.base / "monitoring.json"
        self.usage(google={"updated": NOW, "used": 5, "limit": 20})
        with patch.dict(sys.modules, {"google": Mock(), "google.cloud": cloud}), \
                patch.object(src, "ZoneInfo", return_value=timezone(timedelta(hours=-8))):
            src.collect(NOW)
            cloud.monitoring_v3.MetricServiceClient.assert_not_called()
            config.write_text('{"project":"test-proj","limit":0}', encoding="utf-8")
            self.assertEqual(src.collect(NOW)[2]["status"], "error")
            cloud.monitoring_v3.MetricServiceClient.assert_not_called()
            config.write_text('{"project":"test-proj","limit":20}', encoding="utf-8")
            card = src.collect(NOW)[2]
            self.assertEqual(card["updated"], NOW-50)
            self.assertEqual(card["meters"][0]["used"], 30)
            self.assertIn("估算", card["message"])
            request = client.list_time_series.call_args.kwargs["request"]
            self.assertEqual(request["name"], "projects/test-proj")
            self.assertIn('resource.labels.project_id = "test-proj"', request["filter"])
            self.assertIn("generativelanguage.googleapis.com", request["filter"])
            self.assertEqual(request["interval"]["start_time"].hour, 0)
            self.assertEqual(src.collect(NOW+551)[2]["status"], "stale")
            client.list_time_series.return_value = []
            self.assertEqual(src.collect(NOW)[2]["status"], "missing")


if __name__ == "__main__":
    unittest.main()
