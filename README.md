# ADB 連接工具

macOS 上的 Android 無線偵錯小工具，用 Python + Tk 寫成，以 [uv](https://docs.astral.sh/uv/) 執行。

## 功能

- **連接**
  - 掃描區網（mDNS）找手機，點選即填入位址
  - 用配對碼或 QR Code 配對
  - 無線連接、斷開
  - 自動重連：記住認識的手機，連接 port 變了也能找回來
- **裝置資訊**：系統版本、電量、儲存空間、記憶體、解析度、開機時間
- **檔案傳輸**
  - 推送檔案或資料夾到手機
  - 從手機拉取檔案或資料夾
  - 瀏覽手機上的資料夾來選擇目的地
- **App 管理**
  - 列出已安裝的 App（含中文名稱），可搜尋
  - 備份 APK（含分割 APK）
  - 解除安裝
  - 在電腦上開啟：App 跑在手機的虛擬螢幕上，不影響手機主螢幕
- **鏡像畫面**（scrcpy）：可設定關閉手機螢幕、聲音、最上層、解析度、幀率等選項

## 需求

- macOS
- [uv](https://docs.astral.sh/uv/)：Python 與套件（`qrcode`、`sv-ttk`）都由 uv 自動處理，不需要另外安裝 Python
- adb（Android platform-tools）：`brew install --cask android-platform-tools`
- scrcpy（鏡像畫面、App 中文名稱、在電腦上開啟 App 需要）：`brew install scrcpy`

手機需要 Android 11 以上，並在「開發人員選項」開啟「無線偵錯」。

## 執行

```bash
./adb_gui.py
```

或者用 uv 執行：

```bash
uv run --script adb_gui.py
```

也可以雙擊 `ADB 連接工具.app` 開啟（`.app` 要和 `adb_gui.py` 放在同一個資料夾）。執行記錄寫在 `~/Library/Logs/adb_gui.log`。

設定（上次的位址、認識的手機、推送目的地、鏡像選項）存在 `~/.adb_gui.json`。

## 程式結構

| 檔案 | 內容 |
|---|---|
| `adb_gui.py` | 入口：處理 uv 和 Tk 的啟動設定 |
| `adbgui/app.py` | 主視窗 |
| `adbgui/adb.py` | adb / scrcpy 指令包裝、mDNS 解析、port 掃描 |
| `adbgui/theme.py` | 外觀（sv-ttk，跟隨系統深色 / 淺色） |
| `adbgui/pair_dialog.py` | 配對碼配對視窗 |
| `adbgui/qr_pair.py` | QR Code 配對視窗 |
| `adbgui/remote_picker.py` | 瀏覽手機資料夾（推送目的地、拉取） |
| `adbgui/device_info.py` | 裝置資訊 |
| `adbgui/app_manager.py` | App 管理 |
| `adbgui/mirror.py` | scrcpy 鏡像選項與啟動 |
