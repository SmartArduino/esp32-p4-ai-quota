"""Windows entry point. With no arguments, show the desktop control panel."""

import json
from pathlib import Path
import signal
import socketserver
import sys
import threading
import time

if __package__:
    from . import ai_quota_agent as agent
    from . import sources
else:
    import ai_quota_agent as agent
    import sources


class DesktopServer(socketserver.ThreadingMixIn, agent.Server):
    # Windows allows a second listener on an occupied port with SO_REUSEADDR.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True


class Service:
    """Keep the UI thread free of provider calls. One instance per start."""

    def __init__(self, mode, host, port, lan=False, filename=""):
        if not agent.HOST.fullmatch(host):
            raise ValueError("电脑名称限 1 至 31 个英文字母、数字或 . _ -")
        if not 1 <= port <= 65535:
            raise ValueError("端口范围为 1 至 65535")
        if mode == "file":
            path = Path(filename)
            try:
                agent.file_providers(path)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
                raise ValueError("请选择有效的用量汇总 JSON 文件") from None

            def source(_now):
                return agent.file_providers(path)
        elif mode == "demo":
            source = agent.demo_providers
        elif mode == "live":
            source = agent.live_providers
        else:
            raise ValueError("请选择数据来源")
        self.cache = agent.Cache(source, host, demo=mode == "demo")
        self.server = DesktopServer(("0.0.0.0" if lan else "127.0.0.1", port), self.cache)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.15,), daemon=True)
        self.broadcast = None
        try:
            if mode == "demo":
                self.cache.refresh()
            self.cache.thread.start()
            self.thread.start()
            if lan:
                self.broadcast = threading.Thread(target=agent.announce,
                                                  args=(port, host, self.cache.stop), daemon=True)
                self.broadcast.start()
        except Exception:
            self.close()
            raise

    def close(self):
        self.cache.stop.set()
        if self.thread.is_alive():
            self.server.shutdown()
            self.thread.join()
        self.server.server_close()
        self.cache.close()
        if self.broadcast and self.broadcast.is_alive():
            self.broadcast.join(timeout=1)


def diagnose():
    """Verify the packaged optional modules without using ADC or any account."""
    import tkinter
    from google.cloud import monitoring_v3
    from zoneinfo import ZoneInfo
    print(json.dumps({"tk": tkinter.TkVersion, "google": monitoring_v3.MetricServiceClient.__name__,
                      "zone": ZoneInfo("America/Los_Angeles").key}))


def main():
    if len(sys.argv) == 1:
        if __package__:
            from .desktop_ui import run
        else:
            from desktop_ui import run
        run(Service, agent)
    elif sys.argv[1:] == ["claude"]:
        try:
            print(sources.capture_claude(sys.stdin.buffer, int(time.time())))
        except Exception:
            print("Claude quota unavailable")
            return 1
    elif sys.argv[1:] == ["--licenses"] and getattr(sys, "frozen", False):
        sys.stdout.buffer.write(Path(__file__).with_name("licenses.txt").read_bytes())
    elif sys.argv[1:] == ["--diagnose"]:
        diagnose()
    else:
        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, signal.default_int_handler)
        agent.main()
    return 0


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    raise SystemExit(main())
