# box_ver3 (Cách 3: Build thành .exe duy nhất)

Đóng gói `app_lite.py` + Python + thư viện (`tkinter`, `pillow`, `keyboard`) thành 1 file `box.exe` duy nhất, không lộ file `.py` trong `%TEMP%` khi chạy.

## Thành phần
- `box.exe`: File thực thi đóng gói sẵn bằng PyInstaller (`--onefile --windowed`).
- `run.ps1`: Chạy `box.exe` (từ local nếu có, hoặc tải từ `$APP_EXE_URL`) rồi dọn dẹp.
- `boot.ps1`, `launcher.vbs`: Script khởi chạy giống bản gốc.
- `app_lite.py`: Mã nguồn đã giải mã để bạn chỉnh sửa và build lại khi cần.
- `build_nuitka.ps1`: Script tùy chọn nếu bạn muốn build lại `box.exe` bằng **Nuitka** (khó dịch ngược hơn và ít bị Windows Defender báo nhầm hơn).

## Cách triển khai lên GitHub
1. Upload `box.exe` lên GitHub Releases (ví dụ repo `taphoclaptrinh/box_ver3`).
2. Cập nhật `$APP_EXE_URL` trong `run.ps1` (và URL trong `boot.ps1`) cho đúng repo của bạn.
