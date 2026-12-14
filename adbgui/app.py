"""主視窗。"""
import json
import os
import posixpath
import queue
import re
import shlex
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .adb import ADB, connected_ok, parse_mdns, run_adb, run_adb_long, scan_ports
from . import device_info, mirror, theme
from .app_manager import AppManager
from .pair_dialog import PairWindow
from .qr_pair import QRPairWindow
from .remote_picker import RemoteDirPicker

CONFIG = os.path.expanduser("~/.adb_gui.json")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ADB 連接工具")
        self.resizable(False, False)
        self.cfg = self._load_cfg()
        self.pal = theme.apply(self)
        icon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icon.png")
        self._icon = self._icon_small = None
        if os.path.exists(icon):
            self._icon = tk.PhotoImage(file=icon)  # 存起來避免被回收
            self.iconphoto(True, self._icon)       # macOS 上會變成 Dock 圖示
            self._icon_small = self._icon.subsample(22)
        self._q = queue.Queue()
        self._poll()

        frm = ttk.Frame(self, padding=(18, 14, 18, 16))
        frm.grid(sticky="nsew")
        frm.columnconfigure(0, weight=1)

        # 標題列：圖示、名稱、目前狀態摘要；重啟 adb 放角落，避免誤按
        head = ttk.Frame(frm)
        head.grid(row=0, column=0, sticky="we")
        head.columnconfigure(1, weight=1)
        if self._icon_small:
            ttk.Label(head, image=self._icon_small).grid(row=0, column=0, rowspan=2, padx=(0, 10))
        ttk.Label(head, text="ADB 連接工具", style="Title.TLabel").grid(row=0, column=1, sticky="sw")
        self.summary = tk.StringVar(value="檢查裝置中 ...")
        self.summary_lbl = ttk.Label(head, textvariable=self.summary, style="Muted.TLabel")
        self.summary_lbl.grid(row=1, column=1, sticky="nw")
        ttk.Button(head, text="重啟 adb", command=self.restart_server).grid(row=0, column=2, rowspan=2)

        # 已連接裝置
        dev = theme.card(frm, "已連接裝置", 1)
        dev.columnconfigure(0, weight=1)
        self.devices = theme.tree(dev, [("name", "裝置", 150, False), ("addr", "位址", 200, True),
                                        ("kind", "連線", 80, False)], height=2)
        self.devices.grid(row=0, column=0, sticky="we")
        self.devices.bind("<<TreeviewSelect>>", lambda e: self._load_info())
        # 選取（或唯一）裝置的資訊：系統、電量、儲存、記憶體、解析度、開機時間
        self.info = ttk.Frame(dev)
        self.info.grid(row=1, column=0, sticky="we", pady=(10, 0))
        self.info.columnconfigure((1, 3), weight=1, uniform="info")
        self.info.grid_remove()
        self._info_serial = None
        db = ttk.Frame(dev)
        db.grid(row=2, column=0, sticky="we", pady=(10, 0))
        ttk.Button(db, text="鏡像畫面", style="Accent.TButton", command=self.mirror).pack(side="left")
        ttk.Button(db, text="選項…", command=self.mirror_options).pack(side="left", padx=(4, 0))
        ttk.Button(db, text="斷開", command=self.disconnect_selected).pack(side="left", padx=(12, 6))
        ttk.Button(db, text="全部斷開", command=lambda: self._do("disconnect")).pack(side="left")
        ttk.Button(db, text="重新整理", command=self.refresh).pack(side="right")
        ttk.Button(db, text="App 管理…", command=self.open_apps).pack(side="right", padx=6)

        # 連接新裝置：掃描區網（mDNS）、手動輸入、自動重連、配對
        con = theme.card(frm, "連接新裝置", 3)
        con.columnconfigure(1, weight=1)
        ttk.Label(con, text="區網上的手機（點選即填入）", style="Muted.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Button(con, text="掃描", command=self.scan).grid(row=0, column=2, sticky="e")
        self.found = theme.tree(con, [("kind", "類型", 90, False), ("addr", "位址", 190, False),
                                      ("name", "名稱", 160, True)], height=2)
        self.found.grid(row=1, column=0, columnspan=3, sticky="we", pady=(8, 12))
        # 只回應使用者的點選；<<TreeviewSelect>> 在程式重建表格時也會觸發，會誤開配對視窗
        self.found.bind("<ButtonRelease-1>", lambda e: self.use_found())
        self.found.bind("<Return>", lambda e: self.use_found())
        self._found = []
        ttk.Label(con, text="IP:Port").grid(row=2, column=0, sticky="w")
        self.addr = tk.StringVar(value=self.cfg.get("addr", ""))
        entry = ttk.Entry(con, textvariable=self.addr)
        entry.grid(row=2, column=1, sticky="we", padx=8)
        entry.bind("<Return>", lambda e: self.connect())
        ttk.Button(con, text="連接", style="Accent.TButton", command=self.connect).grid(row=2, column=2)
        cb = ttk.Frame(con)
        cb.grid(row=3, column=0, columnspan=3, sticky="we", pady=(10, 0))
        cb.columnconfigure((0, 1), weight=1, uniform="b")
        ttk.Button(cb, text="自動重連", command=self.auto_reconnect).grid(
            row=0, column=0, sticky="we", padx=(0, 4))
        ttk.Button(cb, text="配對新手機…", command=self.open_pair).grid(
            row=0, column=1, sticky="we", padx=(4, 0))

        # 檔案傳輸
        xf = theme.card(frm, "檔案傳輸", 5)
        xf.columnconfigure(1, weight=1)
        ttk.Label(xf, text="手機目的地").grid(row=0, column=0, sticky="w")
        self.dest = tk.StringVar(value=self.cfg.get("dest", "/sdcard/Download/"))
        ttk.Entry(xf, textvariable=self.dest).grid(row=0, column=1, sticky="we", padx=8)
        ttk.Button(xf, text="瀏覽…", command=self.browse_dest).grid(row=0, column=2)
        xb = ttk.Frame(xf)
        xb.grid(row=1, column=0, columnspan=3, sticky="we", pady=(10, 0))
        xb.columnconfigure((0, 1, 2), weight=1, uniform="x")
        self.xfer_btns = [
            ttk.Button(xb, text="推送檔案…", command=self.push_files),
            ttk.Button(xb, text="推送資料夾…", command=self.push_folder),
            ttk.Button(xb, text="從手機拉取…", command=self.browse_pull),
        ]
        for i, b in enumerate(self.xfer_btns):
            b.grid(row=0, column=i, sticky="we", padx=(0 if i == 0 else 4, 0 if i == 2 else 4))
        self.progress = ttk.Progressbar(xf, mode="determinate", maximum=1)
        self.progress.grid(row=2, column=0, columnspan=3, sticky="we", pady=(12, 0))
        self.progress.grid_remove()   # 傳輸時才顯示
        self._busy = False

        self.status = tk.StringVar(value=f"adb: {ADB}")
        ttk.Label(frm, textvariable=self.status, style="Muted.TLabel", wraplength=460).grid(
            row=7, column=0, sticky="w", pady=(14, 0))

        self._connected = set()
        self._hw = {}          # adb 序號 → 手機硬體序號（ro.serialno）
        self._mdns_addr = {}   # mDNS 服務名稱 → IP:Port
        self._dev_lines = []
        self._reconnecting = False
        self.refresh()
        self.scan()
        self.after(1500, lambda: self.auto_reconnect(quiet=True))

    # --- 動作 ---
    def scan(self):
        self.status.set("掃描中 ...")

        def work():
            found = parse_mdns(run_adb("mdns", "services"))
            self._q.put(lambda: self._show_found(found))
        threading.Thread(target=work, daemon=True).start()

    def use_found(self):
        sel = self.found.selection()
        if not sel or not sel[0].isdigit():
            return
        kind, name, addr = self._found[int(sel[0])]
        if kind == "配對":
            self.open_pair(addr)
        else:
            self.addr.set(addr)
            self.status.set("已填入連接位址，按「連接」即可")

    def open_pair(self, addr=""):
        PairWindow(self, addr)

    def auto_reconnect(self, quiet=False):
        """依序嘗試：mDNS 廣播 → 上次的位址 → 掃描手機 IP 的 port，找回認識的手機。
        quiet=True（開 app 時）只做前兩步，不掃 port，避免每次開啟都對手機發大量連線。"""
        known = self.cfg.get("devices", {})   # 硬體序號 → 上次的 IP:Port
        if not known:
            if not quiet:
                self.status.set("還沒有認識的手機：先手動連接一次，之後就能自動重連")
            return
        if self._reconnecting:
            return
        self._reconnecting = True

        def say(text):
            self._q.put(lambda: self.status.set(text))

        def try_connect(addr):
            return connected_ok(run_adb("connect", addr))

        def work():
            try:
                lines = run_adb("devices").splitlines()[1:]
                live = {l.split()[0] for l in lines if l.split()[1:2] == ["device"]}
                live_hw = {self._hw.get(x) for x in live} | {
                    h for h in known for x in live if h in x}
                for hw, last in known.items():
                    if hw in live_hw:
                        continue
                    say(f"自動重連 {hw}：查詢 mDNS ...")
                    hit = None
                    for kind, name, addr in parse_mdns(run_adb("mdns", "services")):
                        if kind == "連接" and hw in name and try_connect(addr):
                            hit = addr
                            break
                    if not hit and last:
                        say(f"自動重連 {hw}：試上次的位址 {last} ...")
                        if try_connect(last):
                            hit = last
                    if not hit and last and not quiet:
                        host = last.rsplit(":", 1)[0]
                        say(f"自動重連 {hw}：掃描 {host} 的連接 port（最多約 1–3 分鐘）...")
                        port = scan_ports(
                            host, lambda p: try_connect(f"{host}:{p}"),
                            progress=lambda pct: say(f"自動重連 {hw}：掃描 port 中 {pct}% ..."))
                        hit = f"{host}:{port}" if port else None
                    if hit:
                        known[hw] = hit
                        self._q.put(lambda h=hit: (self.addr.set(h), self._save_cfg(addr=h)))
                        say(f"已自動連上 {hit}")
                    elif quiet:
                        say("手機的連接 port 可能變了：按「自動重連」會掃描 port 找回來")
                    else:
                        say(f"找不到 {hw}：請確認手機已開啟「無線偵錯」且在同一個 Wi-Fi")
            finally:
                self._reconnecting = False
                self._q.put(self.refresh)
        threading.Thread(target=work, daemon=True).start()

    def _remember(self, serial):
        """記住已連上的無線裝置：查出硬體序號，存下對應的 IP:Port。"""
        def work():
            hw = run_adb("-s", serial, "shell", "getprop ro.serialno").strip()
            if not hw or " " in hw:
                return
            def save():
                self._hw[serial] = hw
                self._sync_addr()
            self._q.put(save)
        threading.Thread(target=work, daemon=True).start()

    def _pick_serial(self):
        """選取的裝置；沒選時若只有一台手機（同一台可能以 IP 和 mDNS 名稱各列一次）就用它。"""
        sel = self.devices.selection()
        if sel and sel[0] in self._connected:
            return sel[0]
        if len(self._connected) == 1:
            return next(iter(self._connected))
        hws = {self._hw.get(s, s) for s in self._connected}
        if len(hws) == 1:
            return sorted(self._connected, key=lambda s: ":" not in s)[0]   # 優先用 IP:Port
        return None

    # --- 推送 / 拉取 ---
    SKIP = (".DS_Store",)

    def push_files(self):
        paths = filedialog.askopenfilenames(parent=self, title="選擇要推送的檔案")
        if paths:
            self._push([(p, os.path.basename(p)) for p in paths])

    def push_folder(self):
        folder = filedialog.askdirectory(parent=self, title="選擇要推送的資料夾")
        if not folder:
            return
        folder = folder.rstrip("/")
        base = os.path.basename(folder)
        items = []
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for f in sorted(files):
                if f in self.SKIP or f.startswith("._"):
                    continue
                full = os.path.join(root, f)
                items.append((full, os.path.join(base, os.path.relpath(full, folder))))
        if not items:
            self.status.set("資料夾裡沒有檔案")
            return
        self._push(items)

    def _need_serial(self):
        serial = self._pick_serial()
        if not serial:
            self.status.set("請先在「已連接裝置」選一台" if self._connected else "沒有已連接的裝置")
        return serial

    def browse_dest(self):
        if serial := self._need_serial():
            RemoteDirPicker(self, serial, self.dest.get())

    def browse_pull(self):
        if serial := self._need_serial():
            RemoteDirPicker(self, serial, self.cfg.get("pull_from", self.dest.get()), pull=True)

    def pull_items(self, serial, remotes, parent):
        """把手機上的檔案 / 資料夾拉到電腦。回傳 True 表示已開始。"""
        start = self.cfg.get("pull_dir", os.path.expanduser("~/Downloads"))
        local = filedialog.askdirectory(parent=parent, title="存到電腦的哪個資料夾",
                                        initialdir=start if os.path.isdir(start) else "~")
        if not local:
            return False
        clash = [posixpath.basename(r) for r in remotes
                 if os.path.exists(os.path.join(local, posixpath.basename(r)))]
        if clash and not messagebox.askyesno(
                "覆蓋確認", f"{local} 裡已經有：\n" + "\n".join(clash[:8])
                + ("\n…" if len(clash) > 8 else "") + "\n\n要覆蓋嗎？", parent=parent):
            return False
        self._save_cfg(pull_dir=local, pull_from=posixpath.dirname(remotes[0]) + "/")

        def sizes():
            # 先用 du 算各項大小（KB），讓進度條照資料量前進
            out = run_adb("-s", serial, "shell", "du -sk " + " ".join(shlex.quote(r) for r in remotes))
            kb = {}
            for line in out.splitlines():
                parts = line.split("\t", 1)
                if len(parts) == 2 and parts[0].isdigit():
                    kb[parts[1]] = int(parts[0]) * 1024
            return [kb.get(r, 1) for r in remotes]

        jobs = [(posixpath.basename(r), ["-s", serial, "pull", "-a", r, local]) for r in remotes]
        self._transfer("拉取", jobs, sizes, "pulled", local)
        return True

    def _push(self, items):
        """items: [(電腦上的路徑, 手機上相對於目的地的路徑)]，逐檔推送以顯示進度。"""
        serial = self._pick_serial()
        if not serial:
            self.status.set("請先在「已連接裝置」選一台" if self._connected else "沒有已連接的裝置")
            return
        dest = self.dest.get().strip() or "/sdcard/Download/"
        if not dest.startswith("/"):
            self.status.set("目的地要是手機上的絕對路徑，例如 /sdcard/Download/")
            return
        dest = dest.rstrip("/") + "/"
        self.dest.set(dest)
        self._save_cfg(dest=dest)

        jobs = [(rel, ["-s", serial, "push", local, dest + rel]) for local, rel in items]
        self._transfer("推送", jobs, lambda: [os.path.getsize(p) for p, _ in items], "pushed", dest)

    def _transfer(self, verb, jobs, get_sizes, ok_word, where):
        """jobs: [(顯示名稱, adb 參數)]，逐項執行；get_sizes() 在背景執行緒算各項大小給進度條用。"""
        for b in self.xfer_btns:
            b.state(["disabled"])
        self._busy = True
        self.progress.configure(value=0)
        self.progress.grid()
        self.status.set(f"準備{verb} ...")

        def say(text, value=None, maximum=None):
            def ui():
                self.status.set(text)
                if maximum is not None:
                    self.progress.configure(maximum=maximum)
                if value is not None:
                    self.progress.configure(value=value)
            self._q.put(ui)

        def work():
            sizes = get_sizes()
            total = max(sum(sizes), 1)
            say(f"{verb}中 ...", 0, total)
            done_bytes, failed = 0, []
            for i, ((name, args), size) in enumerate(zip(jobs, sizes), 1):
                say(f"{verb} {i}/{len(jobs)}：{name}", done_bytes)
                out = run_adb_long(*args)
                if ok_word not in out or "error:" in out:
                    err = [l for l in out.splitlines() if "error" in l] or out.splitlines() or ["未知錯誤"]
                    failed.append(f"{name}：{err[-1]}")
                done_bytes += size
            mb = sum(sizes) / 1024 / 1024
            if failed:
                say(f"完成 {len(jobs) - len(failed)}/{len(jobs)} 項，失敗：{failed[0]}"
                    + (f" 等 {len(failed)} 項" if len(failed) > 1 else ""), total)
            else:
                say(f"{verb}完成：{len(jobs)} 項（{mb:.1f} MB）→ {where}", total)
            self._q.put(self._transfer_done)
        threading.Thread(target=work, daemon=True).start()

    def _transfer_done(self):
        self._busy = False
        for b in self.xfer_btns:
            b.state(["!disabled"])
        self.after(4000, lambda: self._busy or self.progress.grid_remove())

    def qr_pair(self):
        try:
            QRPairWindow(self)
        except ImportError:
            self.status.set("缺少 qrcode 套件，請用 uv 執行此程式")

    def mirror(self):
        serial = self._need_serial()
        if not serial:
            return
        say = lambda text: self._q.put(lambda: self.status.set(text))
        name = self.devices.item(serial, "values")[0] if self.devices.exists(serial) else serial
        mirror.launch(serial, mirror.build_args(mirror.options(self.cfg)), say, f"鏡像畫面（{name}）")

    def mirror_options(self):
        mirror.MirrorOptions(self)

    def restart_server(self):
        if not messagebox.askyesno(
                "重啟 adb server",
                "會中斷所有 adb 連線（包含正在傳輸的檔案），確定要重啟嗎？"):
            return
        self.status.set("重啟 adb server ...")

        def work():
            run_adb("kill-server")
            out = run_adb("start-server")
            self._q.put(lambda: (self.status.set(out or "adb server 已重啟"),
                                 self.refresh(), self.scan()))
        threading.Thread(target=work, daemon=True).start()
    def connect(self):
        addr = self.addr.get().strip()
        if not addr:
            self.status.set("請輸入 IP:Port")
            return
        if addr.endswith(":"):
            self.status.set("請補上「無線偵錯」主畫面上的 Port（和配對 Port 不同）")
            return
        if ":" not in addr:
            addr += ":5555"
            self.addr.set(addr)
        self._save_addr(addr)
        self._do("connect", addr)

    def disconnect_selected(self):
        serial = self._pick_serial()
        if not serial:
            self.status.set("請先在「已連接裝置」選一台" if self._connected else "沒有已連接的裝置")
            return
        self._do("disconnect", serial)

    def refresh(self):
        def work():
            out = run_adb("devices", "-l")
            lines = [l for l in out.splitlines()[1:] if l.strip()]
            self._q.put(lambda: self._show_devices(lines))
        threading.Thread(target=work, daemon=True).start()

    # --- 輔助 ---
    def _poll(self):
        # 背景執行緒把 UI 更新丟進 queue，由主執行緒執行
        while not self._q.empty():
            self._q.get_nowait()()
        self.after(100, self._poll)

    def _do(self, *args):
        self.status.set(f"執行 adb {' '.join(args)} ...")

        def work():
            out = run_adb(*args)
            self._q.put(lambda: (self.status.set(out or "完成"), self.refresh()))
        threading.Thread(target=work, daemon=True).start()

    MDNS_SUFFIX = "._adb-tls-connect._tcp"
    STATE_TEXT = {"unauthorized": "未授權", "offline": "離線", "authorizing": "授權中"}

    def _describe(self, serial):
        """adb 序號 → (位址, 連線方式)。mDNS 名稱形式的序號用掃描結果查出 IP:Port。"""
        if serial.endswith(self.MDNS_SUFFIX):
            name = serial[:-len(self.MDNS_SUFFIX)]
            return self._mdns_addr.get(name, "（mDNS）"), "Wi-Fi"
        if re.fullmatch(r"[\d.]+:\d+", serial):
            return serial, "Wi-Fi"
        return serial, "USB"

    def _is_connected(self, name, addr):
        return any(addr == self._describe(s)[0] or s.startswith(name + ".") for s in self._connected)

    def _sync_addr(self):
        """已連上的無線手機若查得到 IP:Port，就更新連接欄與自動重連用的記錄。"""
        devices = dict(self.cfg.get("devices", {}))
        for serial in sorted(self._connected):
            addr, kind = self._describe(serial)
            if kind != "Wi-Fi" or not re.fullmatch(r"[\d.]+:\d+", addr):
                continue
            if self.addr.get() != addr:
                self.addr.set(addr)
                self._save_cfg(addr=addr)
            hw = self._hw.get(serial)
            if hw and devices.get(hw) != addr:
                devices[hw] = addr
                self._save_cfg(devices=devices)

    @staticmethod
    def _fill(tree, rows, empty, keep_selection=True):
        keep = tree.selection() if keep_selection else ()
        tree.delete(*tree.get_children())
        for iid, values in rows:
            tree.insert("", "end", iid=iid, values=values)
        if not rows:
            tree.insert("", "end", iid="_empty", values=empty)
        still = [i for i in keep if tree.exists(i)]
        if still:
            tree.selection_set(still)

    def _found_rows(self):
        rows = []
        for i, (kind, name, addr) in enumerate(self._found):
            if kind == "連接" and self._is_connected(name, addr):
                kind = "✓ 已連接"
            # adb-<序號>-<亂數> → 只顯示序號
            m = re.fullmatch(r"adb-(.+)-[^-]+", name)
            rows.append((str(i), (kind, addr, m.group(1) if m else name)))
        return rows

    def _show_found(self, found):
        self._found = found
        # mDNS 廣播時有時無，記住查到過的位址，偶爾一次沒掃到也不會遺失
        self._mdns_addr.update({n: a for k, n, a in found if k == "連接"})
        self._fill(self.found, self._found_rows(), ("", "沒找到手機", ""), keep_selection=False)
        self.status.set(f"找到 {len(found)} 個服務" if found else "區網上沒找到手機：請確認手機已開啟「無線偵錯」且在同一個 Wi-Fi")
        self._refresh_devices_view()
        self._sync_addr()

    def _show_devices(self, lines):
        self._dev_lines = lines
        self._connected = {l.split()[0] for l in lines if l.split()[1:2] == ["device"]}
        for serial in self._connected - self._hw.keys():
            self._remember(serial)
        self._refresh_devices_view()
        self._load_info(force=True)
        if self._found:   # 已連接標記可能變了
            self._fill(self.found, self._found_rows(), ("", "", ""), keep_selection=False)
        self._sync_addr()

    def _load_info(self, force=False):
        serial = self._pick_serial()
        if not serial:
            self._info_serial = None
            self.info.grid_remove()
            return
        if serial == self._info_serial and not force:
            return
        self._info_serial = serial

        def work():
            rows = device_info.fetch(serial)
            self._q.put(lambda: self._show_info(serial, rows))
        threading.Thread(target=work, daemon=True).start()

    def _show_info(self, serial, rows):
        if serial != self._info_serial:
            return
        for w in self.info.winfo_children():
            w.destroy()
        if not rows:
            rows = [("資訊", "讀不到裝置資訊")]
        for i, (key, value) in enumerate(rows):
            r, c = divmod(i, 2)
            ttk.Label(self.info, text=key, style="Muted.TLabel").grid(
                row=r, column=c * 2, sticky="w", padx=(0, 8), pady=1)
            ttk.Label(self.info, text=value).grid(row=r, column=c * 2 + 1, sticky="w", padx=(0, 12), pady=1)
        self.info.grid()

    def open_apps(self):
        if serial := self._need_serial():
            AppManager(self, serial)

    def _refresh_devices_view(self):
        rows = []
        for l in self._dev_lines:
            parts = l.split()
            serial, state = parts[0], (parts[1] if len(parts) > 1 else "")
            props = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
            name = props.get("model", serial).replace("_", " ")
            addr, kind = self._describe(serial)
            if state != "device":
                kind = self.STATE_TEXT.get(state, state)
            rows.append((serial, (name, addr, kind)))
        self._fill(self.devices, rows, ("（沒有已連接的裝置）", "", ""))
        names = [v[0] for s, v in rows if s in self._connected]
        if names:
            self.summary.set("● 已連接：" + "、".join(dict.fromkeys(names)))
            self.summary_lbl.configure(style="Ok.TLabel")
        else:
            self.summary.set("○ 沒有已連接的裝置")
            self.summary_lbl.configure(style="Muted.TLabel")

    def _load_cfg(self):
        try:
            with open(CONFIG) as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_cfg(self, **changes):
        self.cfg.update(changes)
        try:
            with open(CONFIG, "w") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _save_addr(self, addr):
        self._save_cfg(addr=addr)
