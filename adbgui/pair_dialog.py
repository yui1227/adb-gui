"""配對新手機：配對碼配對，或改用 QR Code。"""
import threading
import tkinter as tk
from tkinter import ttk

from .adb import run_adb


class PairWindow(tk.Toplevel):
    """Android 11+ 無線偵錯 →「使用配對碼配對裝置」畫面上的 IP:Port 與 6 位數配對碼。"""

    def __init__(self, app, addr=""):
        super().__init__(app)
        self.app = app
        self.title("配對新手機")
        self.resizable(False, False)
        self.transient(app)
        self.alive = True
        self.protocol("WM_DELETE_WINDOW", self.close)

        frm = ttk.Frame(self, padding=16)
        frm.grid()
        frm.columnconfigure(1, weight=1)

        ttk.Label(frm, text="用配對碼配對", style="Head.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(frm, style="Muted.TLabel", justify="left", text=(
            "手機：開發人員選項 → 無線偵錯 → 使用配對碼配對裝置")).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(2, 10))

        ttk.Label(frm, text="IP:Port").grid(row=2, column=0, sticky="w")
        self.addr = tk.StringVar(value=addr)
        a = ttk.Entry(frm, textvariable=self.addr, width=24)
        a.grid(row=2, column=1, columnspan=2, sticky="we", padx=(8, 0))
        ttk.Label(frm, text="配對碼").grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.code = tk.StringVar()
        c = ttk.Entry(frm, textvariable=self.code, width=10)
        c.grid(row=3, column=1, sticky="w", padx=(8, 0), pady=(8, 0))
        c.bind("<Return>", lambda e: self.pair())
        self.btn = ttk.Button(frm, text="配對", style="Accent.TButton", command=self.pair)
        self.btn.grid(row=3, column=2, sticky="e", pady=(8, 0))

        ttk.Separator(frm).grid(row=4, column=0, columnspan=3, sticky="we", pady=14)
        ttk.Label(frm, text="或用 QR Code", style="Head.TLabel").grid(row=5, column=0, columnspan=3, sticky="w")
        ttk.Button(frm, text="顯示 QR Code…", command=self.qr).grid(
            row=6, column=0, columnspan=3, sticky="we", pady=(8, 0))

        self.msg = tk.StringVar()
        ttk.Label(frm, textvariable=self.msg, style="Muted.TLabel", wraplength=320).grid(
            row=7, column=0, columnspan=3, sticky="w", pady=(12, 0))

        (c if addr else a).focus_set()

    def close(self):
        self.alive = False
        self.destroy()

    def qr(self):
        self.close()
        self.app.qr_pair()

    def pair(self):
        addr, code = self.addr.get().strip(), self.code.get().strip()
        if not addr or not code:
            self.msg.set("請輸入配對畫面上的 IP:Port 和配對碼")
            return
        self.btn.state(["disabled"])
        self.msg.set("配對中 ...")

        def work():
            out = run_adb("pair", addr, code)
            self.app._q.put(lambda: self._done(addr, out))
        threading.Thread(target=work, daemon=True).start()

    def _done(self, addr, out):
        ok = "Successfully paired" in out
        if ok:
            # 連接用的 Port 和配對 Port 不同：把 IP 帶進主視窗，並重新掃描找連接位址
            host = addr.rsplit(":", 1)[0]
            if not self.app.addr.get().startswith(host + ":"):
                self.app.addr.set(host + ":")
            self.app.status.set("配對成功！在「連接新裝置」點選掃描到的手機，或輸入無線偵錯畫面上的 Port")
            self.app.scan()
        if not self.alive:
            return
        if ok:
            self.close()
        else:
            self.btn.state(["!disabled"])
            self.msg.set(f"配對失敗：{out}")
