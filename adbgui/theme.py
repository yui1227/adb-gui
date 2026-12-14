"""外觀：Sun Valley ttk 主題（跟隨 macOS 深色 / 淺色），字型改用系統字型。"""
import subprocess
from tkinter import font, ttk

PALETTE = {
    True:  {"bg": "#1c1c1c", "field": "#2b2b2b", "fg": "#fafafa", "muted": "#9a9a9a",
            "select": "#2f5fa0", "ok": "#4cc38a", "warn": "#e5a54b"},
    False: {"bg": "#fafafa", "field": "#ffffff", "fg": "#1c1c1c", "muted": "#6b6b6b",
            "select": "#cfe1fb", "ok": "#1a7f4b", "warn": "#a8650c"},
}


def system_dark():
    try:
        r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                           capture_output=True, text=True, timeout=2)
        return "Dark" in r.stdout
    except Exception:
        return False


def apply(root):
    """套用主題，回傳配色字典（給非 ttk 元件如 Listbox 用）。"""
    dark = system_dark()
    try:
        import sv_ttk
        sv_ttk.set_theme("dark" if dark else "light", root)
        # 主題切換的事件會把「已存在」元件的文字色全改成預設色（蓋掉樣式的顏色），
        # 所以在建立任何元件之前先把它處理掉
        root.update()
    except ImportError:
        pass
    pal = PALETTE[dark]

    # sv-ttk 預設用 Windows 的 Segoe UI，在 macOS 上改成系統字型
    family = font.nametofont("TkDefaultFont").actual("family")
    for name in font.names(root):
        if name.startswith("SunValley"):
            font.nametofont(name, root).configure(family=family)

    fonts = {
        "title": font.Font(root, family=family, size=20, weight="bold"),
        "head": font.Font(root, family=family, size=14, weight="bold"),
        "small": font.Font(root, family=family, size=12),
    }
    root._fonts = fonts   # 存起來避免被回收
    s = ttk.Style(root)
    s.configure("Title.TLabel", font=fonts["title"])
    s.configure("Head.TLabel", font=fonts["head"])
    s.configure("Muted.TLabel", font=fonts["small"], foreground=pal["muted"])
    s.configure("Ok.TLabel", font=fonts["small"], foreground=pal["ok"])
    s.configure("Warn.TLabel", font=fonts["small"], foreground=pal["warn"])
    s.configure("Treeview", rowheight=28)


    # 純 tk 元件（Listbox）的預設配色
    root.option_add("*Listbox.background", pal["field"])
    root.option_add("*Listbox.foreground", pal["fg"])
    root.option_add("*Listbox.selectBackground", pal["select"])
    root.option_add("*Listbox.selectForeground", pal["fg"])
    root.option_add("*Listbox.highlightThickness", 0)
    root.option_add("*Listbox.borderWidth", 0)
    root.option_add("*Canvas.highlightThickness", 0)
    return pal


def card(parent, title, row, **grid):
    """有標題的卡片區塊，回傳內容 Frame。"""
    ttk.Label(parent, text=title, style="Head.TLabel").grid(
        row=row, column=0, sticky="w", pady=(14, 6))
    body = ttk.Frame(parent, style="Card.TFrame", padding=12)
    body.grid(row=row + 1, column=0, sticky="we", **grid)
    return body


def tree(parent, columns, height):
    """只有欄標題的 Treeview（表格），columns: [(key, 標題, 寬度, 是否延展)]。"""
    t = ttk.Treeview(parent, columns=[c[0] for c in columns], show="headings",
                     height=height, selectmode="browse")
    for key, text, width, stretch in columns:
        t.heading(key, text=text, anchor="w")
        t.column(key, width=width, stretch=stretch, anchor="w")
    return t



