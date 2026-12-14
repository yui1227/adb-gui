#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["qrcode", "sv-ttk"]
# ///
"""簡單的 ADB GUI：掃描、配對（配對碼 / QR Code）、無線連接 / 斷開、自動重連、推送檔案、scrcpy 鏡像。"""
import os
import shutil
import sys

# uv 的 venv 找不到 Tcl/Tk 函式庫，改指向底層 Python 的目錄
for _var, _name in (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6")):
    _p = os.path.join(sys.base_prefix, "lib", _name)
    if _var not in os.environ and os.path.isdir(_p):
        os.environ[_var] = _p

import tkinter as tk

# 被系統 python3（Tk 8.5，畫面會空白）執行時，自動改用 uv 重新啟動
if tk.TkVersion < 8.6:
    _uv = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
    if os.path.exists(_uv):
        os.execv(_uv, [_uv, "run", "--script", os.path.abspath(__file__)])
    sys.exit("系統 Tk 太舊，請用 uv 執行：uv run --script adb_gui.py")

# 上面的 Tcl/Tk 設定必須在任何模組 import tkinter 之前完成
from adbgui.app import App  # noqa: E402

if __name__ == "__main__":
    App().mainloop()
