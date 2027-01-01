"""Chinese Windows control panel for the ESPP4-A companion."""

import ctypes
import ipaddress
import json
from pathlib import Path
import socket
import sys
import time
import tkinter as tk
from tkinter import filedialog, ttk
import webbrowser


BASE = "#0d1217"
PANEL = "#151e26"
FIELD = "#202e38"
MUTED = "#a2b3c1"
TEXT = "#f4f8fa"
GREEN = "#3ed8a4"
GOLD = "#f6bb55"
BLUE = "#72a7ff"
NAMES = ("OpenAI", "Anthropic", "Google")
ACCENTS = (GREEN, GOLD, BLUE)
MODES = {"demo": "演示数据", "live": "实时采集", "file": "导入 JSON"}
STATUS = {"error": "采集失败", "missing": "未配置", "stale": "数据已过期"}
HELP = "https://github.com/SmartArduino/esp32-p4-ai-quota/blob/main/agent/README.md"


def local_addresses():
    ranges = [ipaddress.ip_network(s) for s in ("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8")]
    try:
        ips = {ipaddress.ip_address(info[4][0])
               for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        return []
    return [str(ip) for network in ranges for ip in sorted(ips) if ip in network]


def meter_view(provider, now):
    if provider["status"] != "live":
        message = STATUS.get(provider["status"], "暂无数据")
        if provider["status"] != "stale":
            message = provider["message"] or message
        return "--", 0, message
    meter = provider["meters"][0]
    if 0 < meter["reset"] <= now:
        return "--", 0, "已重置，等待更新"
    if meter["used"] == -1:
        return "--", 0, meter["value"]
    left = 100 - meter["used"]
    return f"{left}%", left, meter["label"] + "剩余"


class Panel:
    def __init__(self, root, service_type, agent):
        self.root, self.service_type, self.agent = root, service_type, agent
        self.service = None
        self.filename = ""
        self.timer = None
        self.cards, self.controls = [], []
        self.mode = tk.StringVar(root, "demo")
        self.host = tk.StringVar(root, "P4-PC")
        self.port = tk.StringVar(root, "8765")
        self.lan = tk.BooleanVar(root, False)
        self.scale = max(1, root.winfo_fpixels("1i") / 96)
        root.title("AI 额度看板 · ESPP4-A 电脑助手")
        root.configure(bg=BASE)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.style()
        self.layout()
        self.configure_mode()
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
        root.resizable(True, False)
        self.poll()

    def px(self, size):
        return round(self.scale * size)

    def font(self, size, bold=False, family="Microsoft YaHei UI"):
        return (family, -self.px(size), "bold" if bold else "normal")

    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", font=self.font(14), background=BASE, foreground=TEXT)
        s.configure("TEntry", fieldbackground=FIELD, foreground=TEXT, insertcolor=TEXT,
                    bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD, padding=self.px(7))
        s.map("TEntry", bordercolor=[("focus", GREEN)], foreground=[("disabled", MUTED)])
        for kind in ("TCheckbutton", "TRadiobutton"):
            s.configure(kind, background=BASE, indicatorbackground=FIELD,
                        indicatorforeground=BASE, indicatorsize=self.px(14), indicatormargin=self.px(6))
            s.map(kind, background=[("active", BASE)], foreground=[("disabled", MUTED)],
                  indicatorbackground=[("selected", GREEN)])
        for kind, bg, fg, active in (("TButton", FIELD, TEXT, "#324550"),
                                     ("Start.TButton", GREEN, BASE, "#6ee5bd"),
                                     ("Stop.TButton", "#ff948a", BASE, "#ffb2ab")):
            s.configure(kind, background=bg, foreground=fg, borderwidth=0, relief="flat",
                        font=self.font(14, True), padding=(self.px(12), self.px(8)))
            s.map(kind, background=[("disabled", PANEL), ("active", active)],
                  foreground=[("disabled", "#7e919e")])

    def label(self, parent, name, size=14, color=TEXT, bold=False, **kw):
        return tk.Label(parent, text=name, fg=color, bg=parent["bg"], font=self.font(size, bold),
                        bd=0, padx=0, pady=0, **kw)

    def layout(self):
        px = self.px
        body = tk.Frame(self.root, bg=BASE, padx=px(24), pady=px(20))
        body.pack(fill="both", expand=True)
        header = tk.Frame(body, bg=BASE)
        header.pack(fill="x")
        self.label(header, "AI 额度看板", 23, TEXT, True).pack(side="left")
        self.label(header, "ESPP4-A  /  电脑助手", 13, MUTED).pack(side="left", padx=px(14))
        self.state = self.label(header, "●  未启动", 14, MUTED, True)
        self.state.pack(side="right")

        deck = tk.Frame(body, bg=BASE)
        deck.pack(fill="x", pady=px(18))
        for i, (name, color) in enumerate(zip(NAMES, ACCENTS)):
            deck.columnconfigure(i * 2, weight=1, uniform="card", minsize=px(214))
            if i:
                deck.columnconfigure(i * 2 - 1, minsize=px(12))
            card = tk.Frame(deck, bg=PANEL, padx=px(13), pady=px(14))
            card.grid(row=0, column=i * 2, sticky="nsew")
            self.label(card, name, 17, TEXT, True).pack()
            dim = px(110)
            gauge = tk.Canvas(card, width=dim, height=dim, bg=PANEL, highlightthickness=0)
            gauge.pack(pady=px(9))
            zone = (px(7), px(7), dim - px(7), dim - px(7))
            gauge.create_oval(*zone, outline=FIELD, width=px(8))
            arc = gauge.create_arc(*zone, outline=color, start=90, extent=0,
                                   style=tk.ARC, width=px(8))
            value = gauge.create_text(dim / 2, dim / 2, fill=TEXT,
                                      font=self.font(27, True, "Segoe UI"))
            caption = self.label(card, "", 13, MUTED, width=1)
            caption.pack(fill="x")
            self.cards.append((gauge, arc, value, caption))

        options = tk.Frame(body, bg=BASE)
        options.pack(fill="x")
        self.label(options, "数据来源", 14, TEXT, True).pack(side="left", padx=(0, px(12)))
        for key, name in MODES.items():
            radio = ttk.Radiobutton(options, text=name, variable=self.mode, value=key,
                                    command=self.configure_mode)
            radio.pack(side="left", padx=(0, px(12)))
            self.controls.append(radio)
        self.browse = ttk.Button(options, text="选择文件", command=self.pick, width=9)
        self.browse.pack(side="right")
        self.description = self.label(body, "", 13, MUTED, anchor="w", width=1)
        self.description.pack(fill="x", pady=(px(6), px(16)))

        fields = tk.Frame(body, bg=BASE)
        fields.pack(fill="x")
        for title, var, width in (("电脑名称", self.host, 16), ("端口", self.port, 7)):
            self.label(fields, title, 14, TEXT, True).pack(side="left")
            entry = ttk.Entry(fields, textvariable=var, width=width, font=self.font(15, family="Segoe UI"))
            entry.pack(side="left", padx=(px(10), px(16)))
            self.controls.append(entry)
        check = ttk.Checkbutton(fields, text="允许 P4-A 通过局域网连接", variable=self.lan,
                                command=self.network_hint)
        check.pack(side="right")
        self.controls.append(check)
        self.warning = self.label(body, "", 13, MUTED, anchor="w")
        self.warning.pack(fill="x", pady=(px(9), px(15)))
        tk.Frame(body, height=1, bg=FIELD).pack(fill="x")

        self.address = self.label(body, "", 14, MUTED, anchor="w", width=1, justify="left")
        self.address.pack(fill="x", pady=(px(14), px(10)))
        actions = tk.Frame(body, bg=BASE)
        actions.pack(fill="x")
        self.toggle = ttk.Button(actions, text="启动服务", style="Start.TButton", width=14,
                                 command=self.switch)
        self.toggle.pack(side="right")
        self.refresh = ttk.Button(actions, text="立即刷新", state="disabled", command=self.request)
        self.refresh.pack(side="right", padx=px(10))
        ttk.Button(actions, text="使用说明", command=lambda: webbrowser.open(HELP)).pack(side="left")
        self.feedback = self.label(actions, "", 13, MUTED)
        self.feedback.pack(side="left", padx=px(12))

    def configure_mode(self):
        mode = self.mode.get()
        self.browse.configure(state="normal" if mode == "file" else "disabled")
        description = {
            "demo": "当前为模拟数值。可直接启动服务，测试屏幕显示与连接。",
            "live": "启动后调用本机 Codex CLI，读取已配置的 Claude 和 Google 数据源。",
            "file": Path(self.filename).name or "请选择包含 providers 数组的汇总 JSON 文件。",
        }
        self.description.configure(text=description[mode])
        self.feedback.configure(text="")
        self.network_hint()
        self.draw()

    def network_hint(self):
        if self.lan.get():
            self.warning.configure(text="仅在可信网络开启。局域网内的设备可通过明文 HTTP 读取用量并请求刷新。", fg=GOLD)
        else:
            self.warning.configure(text="仅本机访问。需要连接触摸屏时，请勾选上方的局域网选项。", fg=MUTED)
        self.address.configure(text="启动后，在屏幕的“连接”页选择这台电脑。" if self.lan.get()
                               else "启动后可在本机浏览器中查看 /board。", fg=MUTED)

    def pick(self):
        name = filedialog.askopenfilename(parent=self.root, title="选择用量汇总文件",
                                          filetypes=[("JSON", "*.json")])
        if name:
            self.filename = name
            self.configure_mode()

    def switch(self):
        if self.service:
            self.stop()
            return
        port = self.port.get().strip()
        host = self.host.get().strip()
        lan = self.lan.get()
        try:
            if not port.isascii() or not port.isdigit() or len(port) > 5:
                raise ValueError("请输入 1 至 65535 之间的端口号")
            self.service = self.service_type(self.mode.get(), host, int(port), lan, self.filename)
        except ValueError as exc:
            self.address.configure(text=str(exc), fg=GOLD)
            return
        except OSError:
            self.address.configure(text="无法启动服务，请确认端口没有被占用或被系统保留。", fg=GOLD)
            return
        self.host.set(host)
        self.port.set(str(int(port)))
        for control in [*self.controls, self.browse]:
            control.configure(state="disabled")
        self.state.configure(text="●  局域网运行中" if lan else "●  本机运行中", fg=GREEN)
        self.refresh.configure(state="normal")
        self.toggle.configure(text="停止服务", style="Stop.TButton")
        if lan:
            endpoints = "   ".join(f"{ip}:{int(port)}" for ip in local_addresses())
            address = f"{host}   ·   " + (endpoints or "未找到私网地址，请检查网络")
        else:
            address = f"本机地址    http://127.0.0.1:{int(port)}/board"
        self.address.configure(text=address, fg=GREEN)
        self.feedback.configure(text="服务启动后每分钟采集一次")
        self.draw()

    def stop(self):
        if self.service:
            self.service.close()
            self.service = None
        for control in self.controls:
            control.configure(state="normal")
        self.state.configure(text="●  已停止", fg=MUTED)
        self.toggle.configure(text="启动服务", style="Start.TButton")
        self.refresh.configure(state="disabled")
        self.configure_mode()

    def request(self):
        if self.service:
            accepted = self.service.cache.request_refresh()
            self.feedback.configure(text="已请求刷新" if accepted else "采集中或距上次采集不足 15 秒")

    def draw(self):
        now = int(time.time())
        if self.service:
            snapshot = json.loads(self.service.cache.read())
            values = [meter_view(p, snapshot["now"]) for p in snapshot["providers"]]
        elif self.mode.get() == "demo":
            values = [meter_view(p, now) for p in self.agent.demo_providers(now)]
        else:
            values = [("--", 0, "等待启动")] * 3
        for (gauge, arc, value, caption), (number, left, description) in zip(self.cards, values):
            gauge.itemconfigure(arc, extent=-min(359.99, left * 3.6))
            gauge.itemconfigure(value, text=number)
            caption.configure(text=description if len(description) <= 17 else description[:16] + "…")

    def poll(self):
        if self.service:
            self.draw()
        self.timer = self.root.after(1000, self.poll)

    def close(self):
        self.root.after_cancel(self.timer)
        if self.service:
            self.service.close()
        self.root.destroy()


def run(service_type, agent):
    if sys.platform == "win32":
        ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    icon = Path(__file__).with_name("quota.ico")
    if icon.is_file():
        root.iconbitmap(default=str(icon))
    Panel(root, service_type, agent)
    root.mainloop()
