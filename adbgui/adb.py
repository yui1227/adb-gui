"""adb / scrcpy 的指令包裝、mDNS 解析與溫和的 port 掃描（不依賴 Tk）。"""
import os
import re
import shutil
import socket
import subprocess
import threading

ADB = shutil.which("adb") or next(
    (p for p in ("/opt/homebrew/bin/adb", "/usr/local/bin/adb",
                 os.path.expanduser("~/Library/Android/sdk/platform-tools/adb"))
     if os.path.exists(p)), "adb")
SCRCPY = shutil.which("scrcpy") or next(
    (p for p in ("/opt/homebrew/bin/scrcpy", "/usr/local/bin/scrcpy") if os.path.exists(p)), None)
SCRCPY_LOG = os.path.expanduser("~/Library/Logs/adb_gui_scrcpy.log")


def scrcpy_env():
    """scrcpy 要用和我們同一個 adb（避免兩個不同版本的 adb server 互相搶）。"""
    env = dict(os.environ, ADB=ADB)
    env["PATH"] = os.path.dirname(ADB) + os.pathsep + env.get("PATH", "")
    return env


def list_app_labels(serial):
    """用 scrcpy --list-apps 取得 {套件名稱: App 名稱}。
    scrcpy 會暫時推它的 scrcpy-server 到手機，向系統查詢有桌面圖示的 App。
    沒裝 scrcpy 或失敗時回傳 {}。"""
    if not SCRCPY:
        return {}
    try:
        r = subprocess.run([SCRCPY, "-s", serial, "--list-apps"], capture_output=True, encoding="utf-8", errors="replace",
                           timeout=60, env=scrcpy_env(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    labels = {}
    for line in (r.stdout + r.stderr).splitlines():
        # 格式：" * 名稱    套件"（* 系統 App、- 使用者安裝），名稱可能含空白
        m = re.match(r"\s*[*-] (.+?)\s+(\S+)$", line)
        if m:
            labels[m.group(2)] = m.group(1).strip()
    return labels


def run_adb(*args):
    try:
        r = subprocess.run([ADB, *args], capture_output=True, encoding="utf-8", errors="replace", timeout=15)
        return (r.stdout + r.stderr).strip()
    except FileNotFoundError:
        return "找不到 adb，請先安裝 platform-tools"
    except subprocess.TimeoutExpired:
        return "逾時"


def run_adb_long(*args):
    """不設逾時，給推送大檔用。"""
    try:
        r = subprocess.run([ADB, *args], capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        return (r.stdout + r.stderr).strip()
    except FileNotFoundError:
        return "找不到 adb，請先安裝 platform-tools"


SERVICE_KIND = {
    "_adb-tls-pairing._tcp": "配對",
    "_adb-tls-connect._tcp": "連接",
    "_adb._tcp": "連接",
}


def parse_mdns(out):
    """解析 `adb mdns services`，回傳 [(種類, 名稱, IP:Port)]。"""
    found = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1].rstrip(".") in SERVICE_KIND:
            found.append((SERVICE_KIND[parts[1].rstrip(".")], parts[0], parts[2]))
    return found


def connected_ok(out):
    return "connected to" in out and "fail" not in out and "cannot" not in out


def scan_ports(host, accept, progress=None, lo=30000, hi=50000, workers=16):
    """無線偵錯的連接 port 是隨機的（約 30000–49999），逐一嘗試 TCP 連線找開著的 port。
    刻意放慢（同時只開少量連線），避免手機網路被大量連線拖慢；
    找到 accept(port) 回傳 True 的 port 就立刻停止並回傳，找不到回傳 None。"""
    lock = threading.Lock()
    state = {"next": lo, "done": 0, "hit": None}

    def probe(port, timeout=1.0):
        with socket.socket() as s:
            s.settimeout(timeout)
            return s.connect_ex((host, port)) == 0

    def worker():
        while True:
            with lock:
                if state["hit"] or state["next"] >= hi:
                    return
                port = state["next"]
                state["next"] += 1
            if probe(port) and accept(port):
                with lock:
                    state["hit"] = state["hit"] or port
            with lock:
                state["done"] += 1
                if progress and state["done"] % 500 == 0:
                    progress(state["done"] * 100 // (hi - lo))

    # 手機 Wi-Fi 省電時第一個封包可能要等上數百毫秒，先喚醒
    for _ in range(3):
        probe(5555, 1.5)
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return state["hit"]
