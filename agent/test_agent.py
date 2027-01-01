"""Offline protocol tests. Only the HTTP test opens a socket, on loopback."""

import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

if __package__:
    from . import ai_quota_agent as agent
else:
    import ai_quota_agent as agent


NOW = 1_800_000_000


def record(**fields):
    return {"id": "openai", "status": "live", "updated": NOW,
            "meters": [{"label": "每周", "used": 66}], **fields}


def project(rows, now=NOW):
    return json.loads(agent.encode_board("PC", rows, now))["providers"]


class ProtocolTests(unittest.TestCase):
    def test_demo_cli(self):
        raw = subprocess.check_output([sys.executable, "-B", agent.__file__,
                                       "--demo", "--once", "--host-name", "WORK-PC"])
        self.assertLessEqual(len(raw), 4096)
        obj = json.loads(raw)
        self.assertTrue(obj["demo"])
        self.assertEqual((obj["host"], obj["version"]), ("WORK-PC", 1))
        self.assertEqual(set(obj), {"host", "version", "now", "demo", "providers"})
        self.assertEqual([r["id"] for r in obj["providers"]], list(agent.IDS))
        first = [p["meters"][0] for p in obj["providers"]]
        self.assertEqual([100 - m["used"] for m in first], [66, 13, 82])
        self.assertEqual(first[-1]["value"], "176 / 1000")
        self.assertTrue(all(m["reset"] > obj["now"] for m in first))

    def test_discovery_format(self):
        self.assertEqual(agent.beacon(8765, "PC-01_A.B"), b"P4-AIQ/1 8765 PC-01_A.B")
        for bad_host in ("", "x" * 32, "x y", "电脑", "x\n"):
            with self.assertRaises(ValueError):
                agent.beacon(8765, bad_host)
        for invalid in (0, 65536, True):
            with self.assertRaises(ValueError):
                agent.beacon(invalid, "PC")

    def test_allowlist_and_absent_providers(self):
        row = record(unrelated="private", meters=[
            {"label": "费用", "used": -1, "value": "$5", "details": "private"}])
        rows = project([row, {"id": "other", "info": "private"}])
        self.assertNotIn("private", json.dumps(rows))
        self.assertEqual([p["status"] for p in rows], ["live", "missing", "missing"])
        self.assertEqual(rows[0]["meters"], [
            {"label": "费用", "used": -1, "value": "$5", "reset": 0}])
        self.assertEqual(project([record(status="error")])[0]["meters"], [])

    def test_malformed_source_is_isolated(self):
        invalid = [record(updated=0), record(updated=NOW + 1), record(status="ok"),
                   record(plan="中" * 16), record(message="!" * 96),
                   record(meters=[]), record(meters=record()["meters"] * 4)]
        for field, val in [("used", True), ("used", 1.5), ("used", -2), ("used", 101),
                           ("used", -1), ("label", "中" * 14), ("label", " "),
                           ("label", "x\ny"), ("reset", -1), ("value", "x" * 48)]:
            invalid.append(record(meters=[{"label": "test", "used": 50, field: val}]))
        for rows in [[row] for row in invalid] + [[record(), record()]]:
            with self.subTest(rows=rows):
                out = project(rows + [record(id="google")])
                self.assertEqual(out[0]["status"], "error")
                self.assertEqual(out[2]["status"], "live")

    def test_source_age_and_reset_boundaries(self):
        self.assertEqual(project([record()], NOW + 600)[0]["status"], "live")
        stale = project([record()], NOW + 601)[0]
        self.assertEqual((stale["status"], stale["updated"]), ("stale", NOW))
        self.assertEqual(project([record(status="stale")])[0]["status"], "stale")
        expired = {"label": "daily", "used": 100, "reset": NOW}
        self.assertEqual(project([record(meters=[expired])])[0]["status"], "stale")
        rows = project([record(meters=[expired, {"label": "weekly", "used": 75}])])
        self.assertEqual(rows[0]["status"], "live")

    def test_file_time_is_preserved_across_refreshes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "aggregate.json"
            path.write_text(json.dumps({"providers": [record()]}), encoding="utf-8-sig")
            cache = agent.Cache(lambda now: agent.file_providers(path), "PC")
            with patch.object(agent.time, "time", return_value=NOW):
                cache.refresh()
                self.assertEqual(json.loads(cache.read())["providers"][0]["status"], "live")
            with patch.object(agent.time, "time", return_value=NOW + 601):
                for _ in range(2):
                    cache.refresh()
                    data = json.loads(cache.read())["providers"][0]
                    self.assertEqual((data["status"], data["updated"]), ("stale", NOW))
            for raw in ("{", "x" * 65537, '{"providers":[],"demo":true}'):
                path.write_text(raw, encoding="utf-8")
                cache.refresh()
                self.assertEqual(json.loads(cache.read())["providers"][0]["status"], "error")

    def test_collection_failure_suppresses_error_details(self):
        def fail(_now):
            raise RuntimeError("private details")

        cache = agent.Cache(fail, "PC")
        cache.refresh()
        self.assertNotIn(b"private", cache.read())
        self.assertEqual(json.loads(cache.read())["providers"][0]["status"], "error")

    def test_refresh_throttle(self):
        cache = agent.Cache(agent.demo_providers, "PC", True)
        with patch.object(agent.time, "monotonic", return_value=0):
            cache.refresh()
        with patch.object(agent.time, "monotonic", return_value=14.9):
            self.assertFalse(cache.request_refresh())
        with patch.object(agent.time, "monotonic", return_value=15):
            self.assertTrue(cache.request_refresh())
            self.assertFalse(cache.request_refresh())

    def test_loopback_serves_cache_while_collecting(self):
        entered, release = threading.Event(), threading.Event()
        calls = []

        def slow_source(now):
            calls.append(now)
            if len(calls) > 1:
                entered.set()
                release.wait(timeout=5)
            return [record(plan=f"sample-{len(calls)}", updated=now)]

        cache = agent.Cache(slow_source, "PC")
        cache.refresh()
        cache.last_start -= agent.MIN_INTERVAL
        cache.thread.start()
        with agent.Server(("127.0.0.1", 0), cache) as server:
            def get(path):
                client = http.client.HTTPConnection(*server.server_address, timeout=2)
                try:
                    client.request("GET", path)
                    res = client.getresponse()
                    body = res.read()
                    if res.status != 200:
                        return res.status
                    self.assertEqual(res.getheader("Cache-Control"), "no-store")
                    self.assertEqual(res.getheader("Content-Length"), str(len(body)))
                    return json.loads(body)["providers"][0]["plan"]
                finally:
                    client.close()

            worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            worker.start()
            try:
                self.assertEqual(get("/refresh"), "sample-1")
                self.assertTrue(entered.wait(timeout=2))
                self.assertEqual(get("/board"), "sample-1")
                self.assertEqual(get("/refresh"), "sample-1")
                self.assertEqual(get("/unknown"), 404)
                release.set()
                deadline = time.monotonic() + 2
                while cache.busy and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertEqual(get("/board"), "sample-2")
                self.assertEqual(len(calls), 2)
            finally:
                release.set()
                cache.close()
                server.shutdown()
                worker.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
