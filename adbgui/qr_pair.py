"""QR Code 配對視窗。"""
import re
import secrets
import string
import threading
import time
import tkinter as tk
from tkinter import ttk

from .adb import parse_mdns, run_adb


class QRPairWindow(tk.Toplevel):
    """QR Code 配對：手機在「無線偵錯 → 使用 QR 圖碼配對裝置」掃描後，
    會用這裡產生的名稱廣播配對服務，找到後用這裡產生的密碼執行 adb pair。"""

    TIMEOUT = 120

    def __init__(self, app):
        super().__init__(app)
        import qrcode  # 延後載入：系統 python3 會先被轉去 uv，避免還沒轉就 import 失敗

        self.app = app
        self.title("QR Code 配對")
        self.resizable(False, False)
        self.alive = True
        self.protocol("WM_DELETE_WINDOW", self.close)

        alphabet = string.ascii_letters + string.digits
        self.name = "ADB_WIFI_" + "".join(secrets.choice(alphabet) for _ in range(8))
        self.password = "".join(secrets.choice(alphabet) for _ in range(10))

        qr = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(f"WIFI:T:ADB;S:{self.name};P:{self.password};;")
        qr.make(fit=True)
        matrix = qr.get_matrix()
        cell = max(4, 260 // len(matrix))
        size = cell * len(matrix)

        frm = ttk.Frame(self, padding=12)
        frm.grid()
        canvas = tk.Canvas(frm, width=size, height=size, bg="white", highlightthickness=0)
        canvas.grid(row=0, column=0)
        for y, row in enumerate(matrix):
            for x, on in enumerate(row):
                if on:
                    canvas.create_rectangle(x * cell, y * cell, (x + 1) * cell, (y + 1) * cell,
                                            fill="black", outline="black")
        ttk.Label(frm, justify="center", text=(
            "手機：開發人員選項 → 無線偵錯\n→ 使用 QR 圖碼配對裝置，掃描上方圖碼")).grid(
            row=1, column=0, pady=(10, 4))
        self.msg = tk.StringVar(value="等待手機掃描 ...")
        ttk.Label(frm, textvariable=self.msg, style="Muted.TLabel", wraplength=280,
                  justify="center").grid(row=2, column=0)
        ttk.Button(frm, text="關閉", command=self.close).grid(row=3, column=0, pady=(8, 0))

        threading.Thread(target=self._work, daemon=True).start()

    def close(self):
        self.alive = False
        self.destroy()

    def _say(self, text):
        self.app._q.put(lambda: self.alive and self.msg.set(text))

    def _find(self, kind, name):
        for k, n, addr in parse_mdns(run_adb("mdns", "services")):
            if k == kind and n == name:
                return addr
        return None

    def _work(self):
        # 1. 等手機用我們的名稱廣播配對服務
        deadline = time.time() + self.TIMEOUT
        addr = None
        while self.alive and time.time() < deadline and not addr:
            addr = self._find("配對", self.name)
            if not addr:
                time.sleep(1)
        if not self.alive:
            return
        if not addr:
            self._say("逾時：沒偵測到手機掃描。請確認手機和電腦在同一個 Wi-Fi，然後重開此視窗")
            return

        # 2. 配對
        self._say(f"偵測到手機（{addr}），配對中 ...")
        out = run_adb("pair", addr, self.password)
        if "Successfully paired" not in out:
            self._say(f"配對失敗：{out}")
            return

        # 3. 配對成功後，找同一台手機的連接服務並自動連接
        m = re.search(r"guid=([^\]\s]+)", out)
        guid = m.group(1) if m else None
        self._say("配對成功，正在尋找連接位址 ...")
        conn = None
        deadline = time.time() + 20
        while guid and self.alive and time.time() < deadline and not conn:
            conn = self._find("連接", guid)
            if not conn:
                time.sleep(1)
        if not conn:
            self._say("配對成功！請在主視窗按「掃描」或手動輸入連接位址後按「連接」")
            self.app._q.put(self.app.scan)
            return
        out = run_adb("connect", conn)
        self._say(f"配對成功，{out}")

        def done():
            self.app.addr.set(conn)
            self.app._save_addr(conn)
            self.app.refresh()
            self.app.scan()
        self.app._q.put(done)
