"""scrcpy 鏡像：選項設定視窗、組參數、啟動並回報啟動失敗。"""
import subprocess
import threading
import tkinter as tk
from tkinter import ttk

from .adb import SCRCPY, SCRCPY_LOG, scrcpy_env

DEFAULTS = {
    "turn_screen_off": False,   # -S
    "stay_awake": False,        # -w（充電時才有效）
    "power_off_on_close": False,
    "always_on_top": False,
    "audio": True,              # scrcpy 預設會轉送聲音（Android 11+）
    "show_touches": False,      # -t
    "max_size": "不限",         # -m
    "max_fps": "不限",          # --max-fps
    "bit_rate": "預設",         # -b
}
MAX_SIZES = ("不限", "2400", "1920", "1600", "1280", "1024", "800")
MAX_FPS = ("不限", "120", "60", "30", "15")
BIT_RATES = ("預設", "16M", "8M", "4M", "2M")
CHECKS = (
    ("turn_screen_off", "鏡像時關閉手機螢幕"),
    ("stay_awake", "保持手機喚醒（充電時才有效）"),
    ("power_off_on_close", "關閉鏡像時鎖定手機螢幕"),
    ("always_on_top", "視窗永遠在最上層"),
    ("audio", "把聲音傳到 Mac（Android 11 以上）"),
    ("show_touches", "顯示觸控位置"),
)


def options(cfg):
    return {**DEFAULTS, **cfg.get("mirror", {})}


def build_args(opts, app_window=False):
    """把選項轉成 scrcpy 參數。app_window=True（在 Mac 上開啟 App 的虛擬螢幕）時，
    不套用會影響手機主螢幕的選項。"""
    args = []
    if not app_window:
        if opts["turn_screen_off"]:
            args.append("--turn-screen-off")
        if opts["stay_awake"]:
            args.append("--stay-awake")
        if opts["power_off_on_close"]:
            args.append("--power-off-on-close")
        if opts["show_touches"]:
            args.append("--show-touches")
    if opts["always_on_top"]:
        args.append("--always-on-top")
    if not opts["audio"]:
        args.append("--no-audio")
    if opts["max_size"] != "不限":
        args.append(f"--max-size={opts['max_size']}")
    if opts["max_fps"] != "不限":
        args.append(f"--max-fps={opts['max_fps']}")
    if opts["bit_rate"] != "預設":
        args.append(f"--video-bit-rate={opts['bit_rate']}")
    return args


def launch(serial, args, say, label):
    """啟動 scrcpy；幾秒內就結束代表失敗，把錯誤訊息交給 say()（在背景執行緒呼叫）。
    回傳 Popen（失敗時回傳 None）。"""
    if not SCRCPY:
        say("找不到 scrcpy，請先安裝：brew install scrcpy")
        return None
    log = open(SCRCPY_LOG, "w")
    proc = subprocess.Popen([SCRCPY, "-s", serial, *args], stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, env=scrcpy_env(), start_new_session=True)
    log.close()
    say(f"啟動 {label} ...")

    def watch():
        try:
            code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            say(f"{label} 已開啟")
            return
        try:
            with open(SCRCPY_LOG) as f:
                lines = [l.strip() for l in f if l.strip()]
        except OSError:
            lines = []
        err = next((l for l in reversed(lines) if "ERROR" in l or "Library not loaded" in l),
                   lines[-1] if lines else f"結束碼 {code}")
        say(f"{label} 啟動失敗：{err}（完整記錄：{SCRCPY_LOG}）")
    threading.Thread(target=watch, daemon=True).start()
    return proc


class MirrorOptions(tk.Toplevel):
    """鏡像選項：改了就存，下次鏡像套用。"""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("鏡像選項")
        self.resizable(False, False)
        self.transient(app)
        opts = options(app.cfg)

        frm = ttk.Frame(self, padding=16)
        frm.grid()
        self.vars = {}
        for i, (key, text) in enumerate(CHECKS):
            v = self.vars[key] = tk.BooleanVar(value=opts[key])
            ttk.Checkbutton(frm, text=text, variable=v, command=self._save).grid(
                row=i, column=0, columnspan=2, sticky="w", pady=2)

        row = len(CHECKS)
        ttk.Separator(frm).grid(row=row, column=0, columnspan=2, sticky="we", pady=10)
        for j, (key, text, values) in enumerate((
                ("max_size", "最大解析度（長邊）", MAX_SIZES),
                ("max_fps", "最高幀率", MAX_FPS),
                ("bit_rate", "影像位元率", BIT_RATES))):
            ttk.Label(frm, text=text).grid(row=row + 1 + j, column=0, sticky="w", pady=3)
            v = self.vars[key] = tk.StringVar(value=opts[key])
            cb = ttk.Combobox(frm, textvariable=v, values=values, state="readonly", width=8)
            cb.grid(row=row + 1 + j, column=1, sticky="e", padx=(12, 0), pady=3)
            cb.bind("<<ComboboxSelected>>", lambda e: self._save())

        ttk.Label(frm, text="Wi-Fi 不穩時降低解析度、幀率或位元率會比較順", style="Muted.TLabel").grid(
            row=row + 4, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Button(frm, text="完成", style="Accent.TButton", command=self.destroy).grid(
            row=row + 5, column=0, columnspan=2, sticky="e", pady=(12, 0))

    def _save(self):
        self.app._save_cfg(mirror={k: v.get() for k, v in self.vars.items()})
