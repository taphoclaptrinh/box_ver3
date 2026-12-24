# Build box.exe bang Nuitka (it bi Windows Defender nhan nham hon PyInstaller, ma nguon bien dich sang C)
# Yeu cau: co ket noi mang de Nuitka tu tai MinGW64 neu chua co C compiler.
$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
uv run --no-cache --with nuitka --with pillow --with keyboard python -m nuitka `
    --onefile `
    --windows-console-mode=disable `
    --enable-plugin=tk-inter `
    --output-dir="$scriptDir" `
    --output-filename="box.exe" `
    --remove-output `
    "$scriptDir\app_lite.py"
