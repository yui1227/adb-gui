"""App 管理：列出已安裝的 App，搜尋、看詳細資訊、備份 APK 到電腦、解除安裝。"""
import os
import posixpath
import shlex
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import mirror, theme
from .adb import list_app_labels, run_adb, run_adb_long

FILTERS = (("使用者安裝", "-3"), ("系統 App", "-s"), ("全部", ""))


def parse_packages(out):
    """pm list packages -f --show-versioncode → [(套件名稱, 版本碼, apk 路徑)]"""
    apps = []
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("package:"):
            continue
        body, _, vcode = line[len("package:"):].partition(" versionCode:")
        path, _, pkg = body.rpartition("=")   # 路徑裡可能有 =，套件名稱沒有
        if pkg:
            apps.append((pkg, vcode.strip(), path))
    return sorted(apps, key=lambda a: a[0].lower())


def human(kb):
    if kb >= 1024 * 1024:
        return f"{kb / 1024 / 1024:.1f} GB"
    if kb >= 1024:
        return f"{kb / 1024:.0f} MB"
    return f"{kb} KB"


class AppManager(tk.Toplevel):
    def __init__(self, app, serial):
        super().__init__(app)
        self.app, self.serial = app, serial
        self.title("App 管理")
        self.transient(app)
        self.alive = True
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._apps = []        # [(套件, 版本碼, 路徑)]
        self._sizes = {}       # 套件 → KB
        self._user = set()     # 使用者安裝的套件（只有這些能解除安裝）
        self._labels = None    # 套件 → App 名稱（scrcpy 查到的；None 表示還沒查）

        frm = ttk.Frame(self, padding=16)
        frm.grid(sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        frm.columnconfigure(0, weight=1)
        frm.rowconfigure(1, weight=1)

        top = ttk.Frame(frm)
        top.grid(row=0, column=0, sticky="we")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="搜尋").grid(row=0, column=0, sticky="w")
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *a: self._render())
        q = ttk.Entry(top, textvariable=self.query)
        q.grid(row=0, column=1, sticky="we", padx=8)
        self.kind = tk.StringVar(value="-3")
        for text, flag in FILTERS:
            ttk.Radiobutton(top, text=text, value=flag, variable=self.kind,
                            command=self.load).grid(row=0, column=2 + FILTERS.index((text, flag)), padx=(6, 0))

        box = ttk.Frame(frm)
        box.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.tree = theme.tree(box, [("name", "名稱", 190, True), ("pkg", "套件名稱", 280, True),
                                     ("ver", "版本碼", 100, False), ("size", "大小", 80, False)], height=14)
        # 沒有桌面圖示的 App（背景服務等）查不到名稱，以灰色顯示套件名稱
        self.tree.tag_configure("nolabel", foreground=app.pal["muted"])
        self.tree.configure(selectmode="extended")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_detail())
        self.tree.bind("<Double-Button-1>", lambda e: self.open_on_mac())

        self.detail = tk.StringVar()
        ttk.Label(frm, textvariable=self.detail, style="Muted.TLabel").grid(
            row=2, column=0, sticky="w", pady=(8, 0))

        btns = ttk.Frame(frm)
        btns.grid(row=3, column=0, sticky="we", pady=(10, 0))
        ttk.Button(btns, text="重新整理", command=self.load).pack(side="left")
        self.act_btns = [
            ttk.Button(btns, text="解除安裝…", command=self.uninstall),
            ttk.Button(btns, text="備份 APK…", command=self.backup),
        ]
        self.act_btns[0].pack(side="right")
        self.act_btns[1].pack(side="right", padx=6)
        ttk.Button(btns, text="在電腦上開啟", style="Accent.TButton", command=self.open_on_mac).pack(
            side="right", padx=(0, 6))

        self.msg = tk.StringVar()
        ttk.Label(frm, textvariable=self.msg, style="Muted.TLabel", wraplength=520).grid(
            row=4, column=0, sticky="w", pady=(10, 0))

        self.load()
        q.focus_set()

    # --- 共用 ---
    def close(self):
        self.alive = False
        self.destroy()

    def _ui(self, fn):
        self.app._q.put(lambda: self.alive and fn())

    def _shell(self, cmd):
        return run_adb("-s", self.serial, "shell", cmd)

    def _selected(self):
        return [i for i in self.tree.selection() if not i.startswith("_")]

    # --- 清單 ---
    def load(self, quiet=False):
        """quiet=True：不覆蓋訊息列（解除安裝後重新讀取時，保留結果訊息）。"""
        flag = self.kind.get()
        if not quiet:
            self.msg.set("讀取 App 清單 ...")

        def work():
            apps = parse_packages(self._shell(f"pm list packages -f --show-versioncode {flag}"))
            user = {p for p, _, _ in parse_packages(self._shell("pm list packages -f -3"))}
            self._ui(lambda: self._loaded(flag, apps, user, quiet))
            if self._labels is None:   # 名稱只查一次（scrcpy 約 1 秒）
                labels = list_app_labels(self.serial)
                self._ui(lambda: self._labeled(labels))
            # 大小：/data/app 底下的算整個安裝資料夾（含分割 APK、原生程式庫），系統 App 算 APK 本身
            targets = {pkg: (posixpath.dirname(path) if path.startswith("/data/app/") else path)
                       for pkg, _, path in apps}
            out = self._shell("du -sk " + " ".join(shlex.quote(t) for t in targets.values()))
            by_path = {}
            for line in out.splitlines():
                kb, _, p = line.partition("\t")
                if kb.isdigit():
                    by_path[p.rstrip("/")] = int(kb)
            sizes = {pkg: by_path[t.rstrip("/")] for pkg, t in targets.items() if t.rstrip("/") in by_path}
            self._ui(lambda: self._sized(flag, sizes))
        threading.Thread(target=work, daemon=True).start()

    def _loaded(self, flag, apps, user, quiet):
        if flag != self.kind.get():
            return
        self._apps, self._user = apps, user
        self._render()
        if not quiet:
            self.msg.set(f"{len(apps)} 個 App" if apps else "讀不到 App 清單")

    def _labeled(self, labels):
        self._labels = labels
        self._render()

    def _sized(self, flag, sizes):
        if flag != self.kind.get():
            return
        self._sizes.update(sizes)
        for pkg, kb in sizes.items():
            if self.tree.exists(pkg):
                self.tree.set(pkg, "size", human(kb))

    def _render(self):
        q = self.query.get().strip().lower()
        keep = self._selected()
        labels = self._labels or {}
        self.tree.delete(*self.tree.get_children())
        # 有名稱的排前面（依名稱），查不到名稱的排後面（依套件名稱）
        apps = sorted(self._apps, key=lambda a: (a[0] not in labels, (labels.get(a[0]) or a[0]).lower()))
        shown = 0
        for pkg, vcode, _ in apps:
            label = labels.get(pkg, "")
            if q and q not in pkg.lower() and q not in label.lower():
                continue
            size = human(self._sizes[pkg]) if pkg in self._sizes else ""
            self.tree.insert("", "end", iid=pkg, values=(label or pkg, pkg, vcode, size),
                             tags=() if label else ("nolabel",))
            shown += 1
        if not shown and self._apps:
            self.tree.insert("", "end", iid="_none", values=("沒有符合的 App", "", "", ""))
        still = [i for i in keep if self.tree.exists(i)]
        if still:
            self.tree.selection_set(still)

    def _show_detail(self):
        sel = self._selected()
        if len(sel) != 1:
            self.detail.set(f"已選 {len(sel)} 個" if sel else "")
            return
        pkg = sel[0]
        self.detail.set(f"{pkg} ...")

        def work():
            out = self._shell(f"dumpsys package {shlex.quote(pkg)} | grep -E 'versionName=|firstInstallTime=|lastUpdateTime=' | head -3")
            info = {}
            for line in out.splitlines():
                k, _, v = line.strip().partition("=")
                info.setdefault(k, v)
            parts = []
            if info.get("versionName"):
                parts.append(f"版本 {info['versionName']}")
            if info.get("firstInstallTime"):
                parts.append(f"安裝 {info['firstInstallTime'][:10]}")
            if info.get("lastUpdateTime"):
                parts.append(f"更新 {info['lastUpdateTime'][:10]}")
            parts.append("使用者安裝" if pkg in self._user else "系統 App")
            text = "・".join(parts)
            self._ui(lambda: self._selected() == [pkg] and self.detail.set(text))
        threading.Thread(target=work, daemon=True).start()

    # --- 動作 ---
    def _set_busy(self, busy):
        for b in self.act_btns:
            b.state(["disabled"] if busy else ["!disabled"])

    def open_on_mac(self):
        """用 scrcpy 在手機上建一個虛擬螢幕跑這個 App，顯示成 Mac 上的獨立視窗；
        手機本身的螢幕不受影響。"""
        sel = self._selected()
        if len(sel) != 1:
            self.msg.set("選一個要開啟的 App（也可以直接雙擊）")
            return
        pkg = sel[0]
        labels = self._labels or {}
        if self._labels is not None and pkg not in labels:
            self.msg.set(f"{pkg} 沒有可開啟的畫面（背景元件或服務）")
            return
        name = labels.get(pkg, pkg)
        args = ["--new-display", f"--start-app={pkg}", f"--window-title={name}",
                *mirror.build_args(mirror.options(self.app.cfg), app_window=True)]
        mirror.launch(self.serial, args, lambda text: self._ui(lambda: self.msg.set(text)), name)

    def backup(self):
        pkgs = self._selected()
        if not pkgs:
            self.msg.set("先選要備份的 App（⌘ / Shift 可多選）")
            return
        start = self.app.cfg.get("pull_dir", os.path.expanduser("~/Downloads"))
        local = filedialog.askdirectory(parent=self, title="APK 要存到哪個資料夾",
                                        initialdir=start if os.path.isdir(start) else "~")
        if not local:
            return
        self.app._save_cfg(pull_dir=local)
        vcodes = {p: v for p, v, _ in self._apps}
        self._set_busy(True)

        def work():
            done, failed = [], []
            for i, pkg in enumerate(pkgs, 1):
                self._ui(lambda i=i, pkg=pkg: self.msg.set(f"備份 {i}/{len(pkgs)}：{pkg} ..."))
                paths = [l[len("package:"):].strip() for l in self._shell(f"pm path {shlex.quote(pkg)}").splitlines()
                         if l.startswith("package:")]
                if not paths:
                    failed.append(pkg)
                    continue
                name = f"{pkg}_{vcodes.get(pkg, '')}".rstrip("_")
                if len(paths) == 1:
                    targets = [(paths[0], os.path.join(local, name + ".apk"))]
                else:   # 分割 APK：放進同名資料夾，之後可用 adb install-multiple 安裝
                    folder = os.path.join(local, name)
                    os.makedirs(folder, exist_ok=True)
                    targets = [(p, os.path.join(folder, posixpath.basename(p))) for p in paths]
                ok = all("pulled" in run_adb_long("-s", self.serial, "pull", src, dst) for src, dst in targets)
                (done if ok else failed).append(pkg)
            text = f"已備份 {len(done)} 個 App → {local}"
            if failed:
                text += f"；失敗：{'、'.join(failed)}"
            self._ui(lambda: (self.msg.set(text), self._set_busy(False)))
        threading.Thread(target=work, daemon=True).start()

    def uninstall(self):
        pkgs = self._selected()
        if not pkgs:
            self.msg.set("先選要解除安裝的 App")
            return
        system = [p for p in pkgs if p not in self._user]
        if system:
            self.msg.set(f"系統 App 不能在這裡解除安裝：{'、'.join(system[:3])}"
                         + (" 等" if len(system) > 3 else ""))
            return
        labels = self._labels or {}
        names = [f"{labels[p]}（{p}）" if p in labels else p for p in pkgs]
        listing = "\n".join(names[:10]) + ("\n…" if len(pkgs) > 10 else "")
        if not messagebox.askyesno(
                "解除安裝", f"要從手機解除安裝這 {len(pkgs)} 個 App 嗎？\n\n{listing}\n\n"
                "App 的資料會一併刪除，無法復原（需要的話先備份 APK）。",
                icon="warning", parent=self):
            return
        self._set_busy(True)

        def work():
            failed = []
            for i, pkg in enumerate(pkgs, 1):
                self._ui(lambda i=i, pkg=pkg: self.msg.set(f"解除安裝 {i}/{len(pkgs)}：{pkg} ..."))
                out = run_adb("-s", self.serial, "uninstall", pkg)
                if "Success" not in out:
                    failed.append(f"{pkg}（{out.splitlines()[-1] if out else '未知錯誤'}）")
            text = f"已解除安裝 {len(pkgs) - len(failed)} 個"
            if failed:
                text += f"；失敗：{'、'.join(failed)}"
            self._ui(lambda: (self.msg.set(text), self._set_busy(False), self.load(quiet=True)))
        threading.Thread(target=work, daemon=True).start()
