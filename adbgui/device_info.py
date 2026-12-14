"""讀取手機資訊（系統版本、電量、儲存空間、記憶體、解析度、開機時間），一次 adb shell 取完。"""
from .adb import run_adb

CMD = ("getprop ro.build.version.release; getprop ro.build.version.sdk; "
       "echo ==B; dumpsys battery; echo ==D; df -k /data; echo ==M; cat /proc/meminfo; "
       "echo ==W; wm size; echo ==U; cat /proc/uptime")

BATTERY_STATUS = {"2": "充電中", "3": "未充電", "4": "未充電", "5": "已充飽"}


def fetch(serial):
    """回傳 [(標籤, 內容)]；讀不到時回傳空清單。"""
    return parse(run_adb("-s", serial, "shell", CMD))


def _gb(kb):
    return kb / 1024 / 1024


def parse(out):
    sec, cur = {"head": []}, "head"
    for line in out.splitlines():
        line = line.strip()
        if line in ("==B", "==D", "==M", "==W", "==U"):
            cur = line[2:]
            sec[cur] = []
        elif line:
            sec[cur].append(line)

    rows = []
    head = sec["head"]
    if len(head) >= 2 and head[1].isdigit():
        rows.append(("系統", f"Android {head[0]}（API {head[1]}）"))

    bat = {}
    for l in sec.get("B", []):
        k, _, v = l.partition(":")
        bat.setdefault(k.strip(), v.strip())   # 取第一個（後面有同名的廠商欄位）
    if bat.get("level", "").isdigit():
        parts = [f"{bat['level']}%"]
        if bat.get("status") in BATTERY_STATUS:
            parts.append(BATTERY_STATUS[bat["status"]])
        if bat.get("temperature", "").lstrip("-").isdigit():
            parts.append(f"{int(bat['temperature']) / 10:.1f}°C")
        rows.append(("電量", "・".join(parts)))

    df = sec.get("D", [])
    if len(df) >= 2:
        f = df[-1].split()
        if len(f) >= 4 and f[1].isdigit() and f[2].isdigit():
            total, used = int(f[1]), int(f[2])
            rows.append(("儲存", f"已用 {_gb(used):.0f} / {_gb(total):.0f} GB（{used * 100 // total}%）"))

    mem = {}
    for l in sec.get("M", []):
        k, _, v = l.partition(":")
        if v.split() and v.split()[0].isdigit():
            mem[k] = int(v.split()[0])
    if "MemTotal" in mem and "MemAvailable" in mem:
        rows.append(("記憶體", f"可用 {_gb(mem['MemAvailable']):.1f} / {_gb(mem['MemTotal']):.1f} GB"))

    for l in sec.get("W", []):
        if l.startswith("Physical size:"):
            rows.append(("解析度", l.split(":", 1)[1].strip().replace("x", " × ")))
            break

    up = sec.get("U", [])
    if up and up[0].split()[0].replace(".", "", 1).isdigit():
        s = int(float(up[0].split()[0]))
        d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
        rows.append(("開機", (f"{d} 天 " if d else "") + f"{h} 小時 {m} 分"))
    return rows
