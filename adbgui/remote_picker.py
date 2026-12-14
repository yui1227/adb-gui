"""瀏覽手機上的檔案：選擇推送目的地，或挑選要拉取到電腦的檔案 / 資料夾。"""
import posixpath
import shlex
import threading
import tkinter as tk
from tkinter import simpledialog, ttk

from .adb import run_adb


class RemoteDirPicker(tk.Toplevel):
    """瀏覽手機上的資料夾。
    pull=False：選一個資料夾填回主視窗的「目的地」。
    pull=True：可多選檔案與資料夾，拉取到電腦。"""

    SHORTCUTS = (("Download", "/sdcard/Download/"), ("DCIM", "/sdcard/DCIM/"),
                 ("Music", "/sdcard/Music/"), ("Movies", "/sdcard/Movies/"),
                 ("Documents", "/sdcard/Documents/"), ("內部儲存空間", "/sdcard/"))

    def __init__(self, app, serial, start, pull=False):
        super().__init__(app)
        self.app, self.serial, self.pull_mode = app, serial, pull
        self.title("從手機拉取" if pull else "選擇手機上的目的地")
        self.transient(app)
        self.alive = True
        self.cur = None
        self.protocol("WM_DELETE_WINDOW", self.close)

        frm = ttk.Frame(self, padding=12)
        frm.grid(sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        frm.columnconfigure(0, weight=1)
        frm.rowconfigure(2, weight=1)

        quick = ttk.Frame(frm)
        quick.grid(row=0, column=0, sticky="w")
        for name, path in self.SHORTCUTS:
            ttk.Button(quick, text=name, command=lambda p=path: self.go(p)).pack(side="left", padx=(0, 4))

        bar = ttk.Frame(frm)
        bar.grid(row=1, column=0, sticky="we", pady=(8, 6))
        bar.columnconfigure(1, weight=1)
        ttk.Button(bar, text="↑ 上一層", command=self.up).grid(row=0, column=0)
        self.path = tk.StringVar()
        e = ttk.Entry(bar, textvariable=self.path)
        e.grid(row=0, column=1, sticky="we", padx=6)
        e.bind("<Return>", lambda ev: self.go(self.path.get()))
        ttk.Button(bar, text="前往", command=lambda: self.go(self.path.get())).grid(row=0, column=2)

        box = ttk.Frame(frm)
        box.grid(row=2, column=0, sticky="nsew")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.lb = tk.Listbox(box, height=16, width=52, exportselection=False, activestyle="none",
                             selectmode="extended" if pull else "browse")
        self.lb.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.lb.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.bind("<Double-Button-1>", lambda ev: self.enter())
        self.lb.bind("<Return>", lambda ev: self.enter())
        self._entries = []   # 與 listbox 對應：(名稱, 是否為資料夾)

        self.msg = tk.StringVar(value="雙擊資料夾進入；⌘ / Shift 可多選" if pull
                                else "雙擊資料夾進入；檔案以灰色顯示")
        ttk.Label(frm, textvariable=self.msg, style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(6, 0))

        btns = ttk.Frame(frm)
        btns.grid(row=4, column=0, sticky="we", pady=(8, 0))
        if pull:
            ttk.Button(btns, text="拉取選取項目…", command=self.pull).pack(side="right")
        else:
            ttk.Button(btns, text="新增資料夾…", command=self.mkdir).pack(side="left")
            ttk.Button(btns, text="選擇此資料夾", command=self.choose).pack(side="right")
        ttk.Button(btns, text="取消", command=self.close).pack(side="right", padx=6)

        self.go(start)
        self.lb.focus_set()

    def close(self):
        self.alive = False
        self.destroy()

    def _shell(self, cmd, then):
        def work():
            out = run_adb("-s", self.serial, "shell", cmd)
            self.app._q.put(lambda: self.alive and then(out))
        threading.Thread(target=work, daemon=True).start()

    def go(self, path):
        path = path.strip() or "/sdcard/"
        if not path.startswith("/"):
            path = posixpath.join(self.cur or "/sdcard/", path)
        path = posixpath.normpath(path).rstrip("/") + "/"
        self.msg.set(f"讀取 {path} ...")
        # -L：跟隨符號連結，讓 /sdcard 這類連結到資料夾的項目也標成資料夾
        self._shell(f"ls -1 -p -A -L {shlex.quote(path)}", lambda out: self._show(path, out))

    def _show(self, path, out):
        lines = [l for l in out.splitlines() if l.strip()]
        errors = [l for l in lines if l.startswith(("ls:", "error:", "adb:"))]
        names = [l for l in lines if l not in errors]
        if errors and not names:
            if self.cur is None:          # 一開始的路徑不存在：退回內部儲存空間
                return self.go("/sdcard/")
            self.msg.set(errors[0])
            self.path.set(self.cur)
            return
        dirs = sorted((n.rstrip("/") for n in names if n.endswith("/")), key=str.lower)
        files = sorted((n for n in names if not n.endswith("/")), key=str.lower)
        self.cur = path
        self.path.set(path)
        self.lb.delete(0, "end")
        self._entries = [(d, True) for d in dirs] + [(f, False) for f in files]
        for name, is_dir in self._entries:
            self.lb.insert("end", f"📁 {name}" if is_dir else f"    {name}")
            if not is_dir and not self.pull_mode:
                self.lb.itemconfig("end", foreground="gray")
        self.msg.set(f"{len(dirs)} 個資料夾、{len(files)} 個檔案" if self._entries else "（空資料夾）")

    def enter(self):
        sel = self.lb.curselection()
        if sel and self._entries[sel[0]][1]:
            self.go(self.cur + self._entries[sel[0]][0])

    def up(self):
        if self.cur and self.cur != "/":
            self.go(posixpath.dirname(self.cur.rstrip("/")))

    def mkdir(self):
        if not self.cur:
            return
        name = simpledialog.askstring("新增資料夾", f"在 {self.cur} 下建立：", parent=self)
        name = (name or "").strip()
        if not name:
            return
        if "/" in name or name in (".", ".."):
            self.msg.set("資料夾名稱不能含有 /")
            return
        target = self.cur + name + "/"

        def after(out):
            if out:
                self.msg.set(f"建立失敗：{out.splitlines()[-1]}")
            else:
                self.go(target)
        self._shell(f"mkdir -p {shlex.quote(target)}", after)

    def pull(self):
        sel = self.lb.curselection()
        if not sel:
            self.msg.set("先選要拉取的檔案或資料夾（⌘ / Shift 可多選）")
            return
        remotes = [self.cur + self._entries[i][0] for i in sel]
        if self.app.pull_items(self.serial, remotes, parent=self):
            self.close()

    def choose(self):
        if not self.cur:
            return
        self.app.dest.set(self.cur)
        self.app._save_cfg(dest=self.cur)
        self.app.status.set(f"目的地：{self.cur}")
        self.close()
