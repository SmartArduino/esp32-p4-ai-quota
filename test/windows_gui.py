"""Exercise the actual Tk controls without contacting an account or broadcasting."""

import http.client
import json
from pathlib import Path
import socket
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import desktop, desktop_ui  # noqa: E402


class Controls(unittest.TestCase):
    def setUp(self):
        root = tk.Tk()
        root.withdraw()
        self.panel = desktop_ui.Panel(root, desktop.Service, desktop.agent)
        self.addCleanup(self.panel.close)
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            self.port = reserve.getsockname()[1]
        self.panel.port.set(str(self.port))

    def test_default_start_refresh_stop_and_restart(self):
        panel = self.panel
        self.assertFalse(panel.lan.get())
        self.assertIsNone(panel.service)
        with patch.object(desktop.agent, "announce") as broadcast:
            for _ in range(2):
                panel.toggle.invoke()
                self.assertEqual(panel.service.server.server_address, ("127.0.0.1", self.port))
                client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
                try:
                    client.request("GET", "/board")
                    data = json.loads(client.getresponse().read())
                finally:
                    client.close()
                self.assertTrue(data["demo"])
                panel.refresh.invoke()
                self.assertTrue(panel.feedback["text"])
                panel.toggle.invoke()
                self.assertIsNone(panel.service)
                self.assertFalse(panel.controls[0].instate(["disabled"]))
            broadcast.assert_not_called()

    def test_validation_and_mode_changes(self):
        panel = self.panel
        panel.host.set("not valid")
        panel.toggle.invoke()
        self.assertIsNone(panel.service)
        panel.host.set("P4-PC")
        panel.port.set("70000")
        panel.toggle.invoke()
        self.assertIsNone(panel.service)
        panel.port.set(str(self.port))
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", self.port))
            occupied.listen()
            panel.toggle.invoke()
            self.assertIsNone(panel.service)
            self.assertIn("占用", panel.address["text"])
        panel.mode.set("file")
        panel.configure_mode()
        panel.toggle.invoke()
        self.assertIsNone(panel.service)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "用量.json"
            path.write_text('{"providers":[]}', encoding="utf-8")
            panel.filename = str(path)
            panel.toggle.invoke()
            self.assertIsNotNone(panel.service)
            panel.toggle.invoke()
        panel.mode.set("live")
        panel.configure_mode()
        self.assertIsNone(panel.service)
        gauge, _, value, _ = panel.cards[0]
        self.assertEqual(gauge.itemcget(value, "text"), "--")

    def test_stale_and_reset_are_hidden(self):
        p = desktop.agent.demo_providers(2_000_000_000)[0]
        self.assertEqual(desktop_ui.meter_view(p, 2_000_000_000)[0], "66%")
        self.assertEqual(desktop_ui.meter_view(p, p["meters"][0]["reset"])[0], "--")
        p["status"] = "stale"
        self.assertEqual(desktop_ui.meter_view(p, 2_000_000_000)[0], "--")


if __name__ == "__main__":
    unittest.main()
