# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "pillow",
#     "keyboard",
# ]
# ///

import io
import os
import re
import sys
import hmac
import json
import time
import base64
import queue
import signal
import ctypes
from ctypes import wintypes
import getpass
import hashlib
import secrets
import threading
import urllib.request
import urllib.error
import tkinter as tk
from PIL import Image, ImageDraw, ImageFont, ImageGrab
import keyboard

# ---------------------------------------------------------
# CẤU HÌNH GEMINI REST API (bản nhẹ, chạy 1 lệnh qua uv)
# ---------------------------------------------------------
# KHÔNG hardcode key vào script. Dùng:
#   - env var: $env:GEMINI_API_KEY hoặc $env:K
#   - .env file ở cùng thư mục script (GEMINI_API_KEY=...)
#   - hoặc chạy --encrypt --save để tạo key mã hóa rồi DÁN vào đây
#     (nhớ chia sẻ script CÙNG với mật khẩu giải mã)
ENCRYPTED_API_KEY = "sL8eQHpYb-e09vJKwGfesJroWfNG37TbMl45IMx8WI5xXaN4T5QmV_6xvA0dPrEX78TRMqnu93hDhXPOhkMAjSfFQvVgd98Izh4ptTEq1kRPMs5Thsgpjfl6hQVyG9DasRZ7FEA="   # tạo bằng: python app_lite.py --encrypt --save
ENCRYPTED_BACKUP_KEY = "SB9MC7o1qROa8afwNkSaD0E7K7sulHprmJ0gVPMH6vFojJO0jzO4Ly8stGL8zh6mIIDwTxk-6xI3PFrQKAdHowgO6ArQtikRX7gai9VowvP3aO2ol5QRISF_b5YLrUKthvGmEPn2ceApNYztK9KjFJQw3wR80OBCLw=="


def _keystream(enc_key: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hashlib.sha256(enc_key + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:length])


def encrypt_key(api_key: str, password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000, dklen=64)
    enc_key, mac_key = dk[:32], dk[32:]
    pt = api_key.encode("utf-8")
    ct = bytes(a ^ b for a, b in zip(pt, _keystream(enc_key, len(pt))))
    tag = hmac.new(mac_key, salt + ct, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(salt + tag + ct).decode("ascii")


def decrypt_key(token: str, password: str) -> str:
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    if len(raw) < 49:
        raise ValueError("Dữ liệu mã hóa không hợp lệ.")
    salt, tag, ct = raw[:16], raw[16:48], raw[48:]
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000, dklen=64)
    enc_key, mac_key = dk[:32], dk[32:]
    expected = hmac.new(mac_key, salt + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("Sai mật khẩu!")
    pt = bytes(a ^ b for a, b in zip(ct, _keystream(enc_key, len(ct))))
    return pt.decode("utf-8")


def _read_dotenv_var(var_name: str) -> str:
    base_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    env_path = os.path.join(base_dir, ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == var_name:
                    return v.strip().strip('"').strip("'")
    return ""


def _read_dotenv_key():
    return _read_dotenv_var("GEMINI_API_KEY")


def _get_cfg_var(name: str, default: str = "") -> str:
    val = os.environ.get(name, "").strip()
    return val if val else (_read_dotenv_var(name) or default)


def _prompt_secret(prompt_text):
    try:
        return getpass.getpass(prompt_text).strip()
    except Exception:
        return input(prompt_text).strip()


def _gui_prompt_password(title: str, prompt_text: str):
    """Hiển thị cửa sổ nhập mật khẩu nổi trên cùng, căn giữa màn hình."""
    from tkinter import messagebox
    for _ in range(3):
        result = {"pw": None}
        win = tk.Tk()
        win.title(title)
        win.resizable(False, False)
        win.attributes("-topmost", True)

        w, h = 320, 130
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        tk.Label(win, text=prompt_text, anchor="w").pack(fill="x", padx=16, pady=(14, 4))
        entry = tk.Entry(win, show="*", width=36)
        entry.pack(padx=16, pady=(0, 12))

        btn_frame = tk.Frame(win)
        btn_frame.pack(pady=(0, 10))

        def on_ok(_event=None):
            result["pw"] = entry.get()
            win.destroy()

        def on_cancel(_event=None):
            result["pw"] = None
            win.destroy()

        tk.Button(btn_frame, text="OK", width=10, command=on_ok).pack(side="left", padx=6)
        tk.Button(btn_frame, text="Hủy", width=10, command=on_cancel).pack(side="left", padx=6)
        win.bind("<Return>", on_ok)
        win.bind("<Escape>", on_cancel)
        win.protocol("WM_DELETE_WINDOW", on_cancel)

        win.update_idletasks()
        win.deiconify()
        win.lift()
        win.focus_force()
        entry.focus_set()
        win.mainloop()

        pw = result["pw"]
        if pw is None:
            return None
        pw = pw.strip()
        if not pw:
            continue
        try:
            return decrypt_key(ENCRYPTED_API_KEY, pw)
        except ValueError as e:
            err_root = tk.Tk()
            err_root.withdraw()
            err_root.attributes("-topmost", True)
            messagebox.showerror(title, str(e), parent=err_root)
            err_root.destroy()
    err_root = tk.Tk()
    err_root.withdraw()
    err_root.attributes("-topmost", True)
    messagebox.showerror(title, "Sai mật khẩu quá 3 lần.", parent=err_root)
    err_root.destroy()
    raise ValueError("Sai mật khẩu quá 3 lần.")


def _load_api_key(interactive: bool = False):
    for env_name in ("GEMINI_API_KEY", "K"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    dotenv_key = _read_dotenv_key()
    if dotenv_key:
        return dotenv_key
    if ENCRYPTED_API_KEY:
        pw = os.environ.get("P", "").strip()
        if pw:
            return decrypt_key(ENCRYPTED_API_KEY, pw)
        if interactive and sys.stdin and sys.stdin.isatty():
            for _ in range(3):
                pw = _prompt_secret("Password: ")
                if not pw:
                    continue
                try:
                    return decrypt_key(ENCRYPTED_API_KEY, pw)
                except ValueError as e:
                    print(e)
            raise ValueError("Sai mật khẩu quá 3 lần.")
        if interactive:
            res = _gui_prompt_password("Box", "Nhập mật khẩu:")
            if res:
                return res
            raise ValueError("Đã hủy nhập mật khẩu.")
    if interactive and sys.stdin and sys.stdin.isatty():
        return input("GEMINI_API_KEY: ").strip()
    return ""


def _cli_encrypt(save: bool = False):
    raw_key = ""
    for env_name in ("GEMINI_API_KEY", "K"):
        val = os.environ.get(env_name, "").strip()
        if val:
            raw_key = val
            break
    if not raw_key:
        raw_key = _read_dotenv_key()
    if not raw_key:
        raw_key = _prompt_secret("GEMINI_API_KEY: ")
    if not raw_key:
        print("Không có GEMINI_API_KEY để mã hóa.")
        sys.exit(1)

    pw1 = _prompt_secret("Nhập mật khẩu ngắn: ")
    if not pw1:
        print("Mật khẩu không được để trống.")
        sys.exit(1)
    pw2 = _prompt_secret("Nhập lại mật khẩu: ")
    if pw1 != pw2:
        print("Hai lần nhập mật khẩu không khớp.")
        sys.exit(1)

    token = encrypt_key(raw_key, pw1)
    if save:
        path = os.path.abspath(__file__)
        with open(path, "r", encoding="utf-8") as f:
            src = f.read()
        new_src, count = re.subn(
            r'^ENCRYPTED_API_KEY\s*=\s*".*?"',
            lambda _m: f'ENCRYPTED_API_KEY = "{token}"',
            src,
            count=1,
            flags=re.MULTILINE,
        )
        if count != 1:
            print("Không tìm thấy dòng ENCRYPTED_API_KEY trong file để tự lưu.")
            sys.exit(1)
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_src)
        print("Đã mã hóa và lưu ENCRYPTED_API_KEY vào app_lite.py.")
    print(f'ENCRYPTED_API_KEY = "{token}"')


API_KEY = _load_api_key(interactive=False)
MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = ["gemini-3.1-flash-lite"]
# API dự phòng chuẩn OpenAI-compatible (OpenRouter / OpenAI / Groq / Ollama...)
# Có thể điền trực tiếp hoặc truyền qua env / .env: BACKUP_API_URL, BACKUP_API_KEY, BACKUP_MODEL (hoặc OPENROUTER_API_KEY / OPENAI_API_KEY)
BACKUP_API_URL = "https://openrouter.ai/api/v1/chat/completions"
BACKUP_API_KEY = ""
BACKUP_MODEL = "google/gemma-4-31b-it:free"
BACKUP_FALLBACK_MODELS = [
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "openrouter/free",
]
THINKING_LEVEL = "LOW"        # "LOW" cân bằng tốc độ + độ chính xác; "MINIMAL" nhanh hơn nữa
API_TIMEOUT_SEC = 15
IMG_MAX_SIDE = 1280
IMG_JPEG_QUALITY = 80
MAX_CHAT_TURNS = 3
MAX_HISTORY = 20

# ---------------------------------------------------------
# GIAO DIỆN Ô ĐÁP ÁN
# ---------------------------------------------------------
THEME = "dark"        # "dark" = chữ sáng viền tối mảnh (đọc rõ trên cả nền sáng lẫn nền tối); "light" = chữ tối viền sáng mảnh
TRANSPARENT_BG = True # True = xóa nền hoàn toàn bằng per-pixel alpha (không lỗi font); False = nền hộp mờ
BOX_W, BOX_H = 260, 120
FONT_FAMILY = "Segoe UI"
FONT_SIZE = 13        # cỡ chữ px cho TrueType (nhỏ gọn, sắc nét)
OPACITY_IDLE = 1.0
OPACITY_HOVER = 1.0

PALETTE = {
    "dark": {
        "bg": "#1a1b1e", "border": "#303238",
        "text": "#e4e7ec", "dim": "#9aa0aa", "header": "#a6aebc", "error": "#e09090",
        "text_rgba": (240, 243, 248, 255), "dim_rgba": (185, 192, 204, 255),
        "header_rgba": (195, 202, 214, 255), "error_rgba": (248, 150, 150, 255),
        "stroke_rgba": (16, 18, 22, 210),
    },
    "light": {
        "bg": "#f3f4f6", "border": "#d0d4dc",
        "text": "#1f2328", "dim": "#6b7280", "header": "#57606a", "error": "#b25555",
        "text_rgba": (26, 30, 36, 255), "dim_rgba": (85, 92, 104, 255),
        "header_rgba": (72, 80, 92, 255), "error_rgba": (185, 55, 55, 255),
        "stroke_rgba": (252, 252, 254, 220),
    },
}


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
        ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte),
    ]


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _LayeredRenderer:
    def __init__(self):
        self.user32 = ctypes.windll.user32
        self.gdi32 = ctypes.windll.gdi32
        self.user32.GetDC.argtypes = [wintypes.HWND]
        self.user32.GetDC.restype = wintypes.HDC
        self.user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        self.user32.ReleaseDC.restype = ctypes.c_int
        self.user32.UpdateLayeredWindow.argtypes = [
            wintypes.HWND, wintypes.HDC, ctypes.POINTER(_POINT), ctypes.POINTER(_SIZE),
            wintypes.HDC, ctypes.POINTER(_POINT), wintypes.COLORREF, ctypes.POINTER(_BLENDFUNCTION), wintypes.DWORD,
        ]
        self.user32.UpdateLayeredWindow.restype = wintypes.BOOL
        self.gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        self.gdi32.CreateCompatibleDC.restype = wintypes.HDC
        self.gdi32.CreateDIBSection.argtypes = [
            wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
        ]
        self.gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        self.gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        self.gdi32.SelectObject.restype = wintypes.HGDIOBJ
        self.gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        self.gdi32.DeleteObject.restype = wintypes.BOOL
        self.gdi32.DeleteDC.argtypes = [wintypes.HDC]
        self.gdi32.DeleteDC.restype = wintypes.BOOL

        fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        font_file = None
        for name in ("segoeui.ttf", "arial.ttf", "tahoma.ttf"):
            cand = os.path.join(fonts_dir, name)
            if os.path.exists(cand):
                font_file = cand
                break
        if font_file:
            self.font = ImageFont.truetype(font_file, FONT_SIZE)
            self.header_font = ImageFont.truetype(font_file, max(FONT_SIZE - 2, 10))
        else:
            self.font = ImageFont.load_default()
            self.header_font = self.font
        self.line_h = FONT_SIZE + 5
        self.header_h = max(FONT_SIZE - 2, 10) + 5

    @staticmethod
    def _wrap_text(draw, text, font, max_w):
        lines = []
        for para in (text or "").splitlines() or [""]:
            if not para:
                lines.append("")
                continue
            cur = ""
            for ch in para:
                nxt = cur + ch
                if cur and draw.textlength(nxt, font=font) > max_w:
                    lines.append(cur)
                    cur = ch
                else:
                    cur = nxt
            if cur:
                lines.append(cur)
        return lines

    def render_and_blit(self, hwnd, width, height, body, header, kind, theme, scroll_y, opacity, scroll_bottom=False):
        img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        max_w = max(width - 10, 40)

        items = []
        if header:
            for ln in self._wrap_text(draw, header, self.header_font, max_w):
                items.append((ln, self.header_font, theme["header_rgba"], self.header_h))
        body_color = {
            "answer": theme["text_rgba"],
            "status": theme["dim_rgba"],
            "error": theme["error_rgba"],
        }.get(kind, theme["text_rgba"])
        for ln in self._wrap_text(draw, body, self.font, max_w):
            items.append((ln, self.font, body_color, self.line_h))

        total_h = sum(h for _, _, _, h in items) + 6
        max_scroll = max(0, total_h - height)
        if scroll_bottom:
            scroll_y = max_scroll
        else:
            scroll_y = max(0, min(scroll_y, max_scroll))

        y = 3 - scroll_y
        stroke = theme["stroke_rgba"]
        for ln, fnt, color, lh in items:
            if y + lh > 0 and y < height:
                draw.text((5, y), ln, font=fnt, fill=color, stroke_width=1, stroke_fill=stroke)
            y += lh

        raw = bytearray(img.tobytes("raw", "BGRA"))
        for i in range(0, len(raw), 4):
            a = raw[i + 3]
            if a != 255:
                raw[i] = (raw[i] * a) // 255
                raw[i + 1] = (raw[i + 1] * a) // 255
                raw[i + 2] = (raw[i + 2] * a) // 255

        hdc_screen = self.user32.GetDC(None)
        hdc_mem = self.gdi32.CreateCompatibleDC(hdc_screen)
        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = width
        bmi.biHeight = -height
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        bits = ctypes.c_void_p()
        hbmp = self.gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        ctypes.memmove(bits, bytes(raw), len(raw))
        old = self.gdi32.SelectObject(hdc_mem, hbmp)

        pt_src = _POINT(0, 0)
        sz = _SIZE(width, height)
        alpha_byte = max(1, min(255, int(opacity * 255)))
        blend = _BLENDFUNCTION(0, 0, alpha_byte, 1)
        ok = self.user32.UpdateLayeredWindow(
            hwnd, hdc_screen, None, ctypes.byref(sz),
            hdc_mem, ctypes.byref(pt_src), 0, ctypes.byref(blend), 2,
        )

        self.gdi32.SelectObject(hdc_mem, old)
        self.gdi32.DeleteObject(hbmp)
        self.gdi32.DeleteDC(hdc_mem)
        self.user32.ReleaseDC(None, hdc_screen)
        return scroll_y, max_scroll, bool(ok)


def _win_clear_clipboard():
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_bool
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_bool
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_bool
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
                return True
            finally:
                user32.CloseClipboard()
        time.sleep(0.01)
    return False


def _win_get_clipboard():
    if sys.platform != "win32":
        return ""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    CF_UNICODETEXT = 13
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_bool
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_bool
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_bool
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if not handle:
                    return ""
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return ""
                try:
                    return ctypes.wstring_at(ptr)
                finally:
                    kernel32.GlobalUnlock(handle)
            finally:
                user32.CloseClipboard()
        time.sleep(0.01)
    return ""

# ---------------------------------------------------------
# PHÍM TẮT (nhấn rồi nhả nhanh < 0.6s)
#   Left Shift  : ẩn/hiện ô đáp án
#   Left Ctrl   : gửi phần chữ đang bôi đen
#   Left Alt    : chụp màn hình và hỏi
#   Right Shift : bắt đầu cuộc trò chuyện mới (bỏ ngữ cảnh cũ)
#   ← / →       : xem câu trả lời trước / sau (khi ô đang hiện)
#   Esc         : tắt chương trình
# ---------------------------------------------------------

SYSTEM_PROMPT = """Bạn là người giải đề. Đọc nội dung/ảnh bên dưới, tự xác định câu hỏi và dạng bài, rồi CHỈ trả ra đáp án cuối cùng ở dạng NGẮN NHẤT có thể mà vẫn đủ ý.

NGUYÊN TẮC:
- Mỗi câu một dòng, đánh số theo đề (nếu đề không đánh số thì trả lời lần lượt theo thứ tự).
- Giữ nguyên ngôn ngữ, ký hiệu, đơn vị mà đề dùng (đề tiếng Anh thì đáp án tiếng Anh).
- Tuyệt đối KHÔNG giải thích, không viết nháp, không lặp lại đề, không mở đầu hay kết luận.
- Nếu có chỗ mơ hồ hoặc ảnh hơi mờ, chọn cách hiểu khả dĩ nhất, không hỏi lại.
- Nếu là câu hỏi nối tiếp trong cùng hội thoại ("giải thích câu 3", "tại sao", "làm lại với số liệu khác"), dùng ngữ cảnh trước và vẫn trả lời ngắn nhất có thể.

ĐỊNH DẠNG THEO DẠNG BÀI:
- Trắc nghiệm: 1A, 2B (nhiều đáp án đúng thì 3AC).
- Đúng/Sai: số câu + Đúng/Sai hoặc theo từng ý (4a Đ, 4b S...).
- Điền khuyết: số câu + từ/cụm cần điền (nhiều chỗ trống cách nhau bằng dấu ;).
- Ghép cặp / nối: 1-c, 2-a, 3-b.
- Sắp xếp thứ tự: 3-1-4-2.
- Tính toán: chỉ kết quả cuối kèm đơn vị, làm tròn theo yêu cầu của đề.
- Trả lời ngắn / dịch / viết lại câu: chỉ câu hoặc cụm từ kết quả.
- Code: chỉ đoạn code cần thiết hoặc kết quả đầu ra.
"""


def _load_backup_config():
    """Trả về (url, api_key, models) cho API dự phòng chuẩn OpenAI-compatible nếu có."""
    url = _get_cfg_var("BACKUP_API_URL", BACKUP_API_URL)
    key = _get_cfg_var("BACKUP_API_KEY", BACKUP_API_KEY)
    model = _get_cfg_var("BACKUP_MODEL", BACKUP_MODEL)
    models = [model] + [m for m in BACKUP_FALLBACK_MODELS if m != model] if model else list(BACKUP_FALLBACK_MODELS)
    if key and url and models:
        return url, key, models

    or_key = _get_cfg_var("OPENROUTER_API_KEY")
    if or_key:
        return (
            url or "https://openrouter.ai/api/v1/chat/completions",
            or_key,
            models or ["google/gemma-4-31b-it:free", "openrouter/free"],
        )

    oa_key = _get_cfg_var("OPENAI_API_KEY")
    if oa_key:
        return (
            url or "https://api.openai.com/v1/chat/completions",
            oa_key,
            [_get_cfg_var("BACKUP_MODEL") or "gpt-4o-mini"],
        )

    if ENCRYPTED_BACKUP_KEY:
        pw = os.environ.get("P", "").strip()
        if pw:
            try:
                return (
                    url or "https://openrouter.ai/api/v1/chat/completions",
                    decrypt_key(ENCRYPTED_BACKUP_KEY, pw),
                    models,
                )
            except ValueError:
                pass
    return "", "", []


def _gemini_to_openai_messages(contents):
    """Chuyển cấu trúc contents của Gemini (text + inlineData) sang OpenAI messages."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for item in contents:
        role = "assistant" if item.get("role") == "model" else "user"
        parts = item.get("parts") or []
        if role == "assistant" or all("text" in p and "inlineData" not in p for p in parts):
            text = "\n".join(p.get("text", "") for p in parts if p.get("text"))
            messages.append({"role": role, "content": text})
        else:
            oai_parts = []
            for p in parts:
                if "inlineData" in p:
                    mime = p["inlineData"].get("mimeType", "image/jpeg")
                    data = p["inlineData"].get("data", "")
                    oai_parts.append({
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{data}"},
                    })
                elif p.get("text"):
                    oai_parts.append({"type": "text", "text": p["text"]})
            messages.append({"role": role, "content": oai_parts})
    return messages


def stream_openai_compat(url, api_key, models, contents, cancel_event=None, on_chunk=None):
    """Gọi endpoint chuẩn OpenAI Chat Completions SSE với fallback giữa các model dự phòng."""
    if isinstance(models, str):
        models = [models]
    messages = _gemini_to_openai_messages(contents)
    last_err = None

    for idx, model in enumerate(models):
        payload = json.dumps({
            "model": model,
            "messages": messages,
            "temperature": 0.0,
            "stream": True,
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        emitted = []
        try:
            with urllib.request.urlopen(req, timeout=API_TIMEOUT_SEC) as resp:
                for raw in resp:
                    if cancel_event and cancel_event.is_set():
                        return ""
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    obj = json.loads(data)
                    for choice in obj.get("choices") or []:
                        delta = (choice.get("delta") or {}).get("content")
                        if delta:
                            emitted.append(delta)
                            if on_chunk:
                                on_chunk(delta)
            return "".join(emitted)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:200]
            last_err = RuntimeError(f"Backup HTTP {e.code}: {body}")
        except Exception as e:
            last_err = e

        if (cancel_event and cancel_event.is_set()) or emitted or idx == len(models) - 1:
            raise last_err

    raise last_err


def stream_gemini(api_key, contents, cancel_event=None, on_chunk=None):
    """Gọi Gemini REST SSE với fallback tự động giữa các model và sang API dự phòng."""
    backup_url, backup_key, backup_model = _load_backup_config()
    if not api_key:
        if backup_url and backup_key and backup_model:
            return stream_openai_compat(backup_url, backup_key, backup_model, contents, cancel_event, on_chunk)
        raise RuntimeError("Chưa có GEMINI_API_KEY (truyền qua $env:K, $env:GEMINI_API_KEY hoặc .env).")

    gen_cfg = {"temperature": 0.0}
    if THINKING_LEVEL:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": THINKING_LEVEL}

    payload = json.dumps({
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": gen_cfg,
    }).encode("utf-8")

    models_to_try = [MODEL] + [m for m in FALLBACK_MODELS if m != MODEL]
    last_err = None

    for idx, model_name in enumerate(models_to_try):
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:streamGenerateContent?alt=sse&key={api_key}"
        )
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        emitted = []
        try:
            with urllib.request.urlopen(req, timeout=API_TIMEOUT_SEC) as resp:
                for raw in resp:
                    if cancel_event and cancel_event.is_set():
                        return ""
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    obj = json.loads(data)
                    for cand in obj.get("candidates") or []:
                        for part in (cand.get("content") or {}).get("parts") or []:
                            if part.get("thought"):
                                continue
                            text = part.get("text")
                            if text:
                                emitted.append(text)
                                if on_chunk:
                                    on_chunk(text)
            return "".join(emitted)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:200]
            last_err = RuntimeError(f"HTTP {e.code}: {body}")
        except Exception as e:
            last_err = e

        if (cancel_event and cancel_event.is_set()) or emitted:
            raise last_err
        if idx == len(models_to_try) - 1:
            if backup_url and backup_key and backup_model:
                return stream_openai_compat(backup_url, backup_key, backup_model, contents, cancel_event, on_chunk)
            raise last_err

    raise last_err


class AIWorker:
    def __init__(self, ui_queue):
        self.ui_queue = ui_queue
        self.chat_contents = []
        self._cancel = threading.Event()
        self._thread = None

    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, mode, target_text="", image_bytes=b""):
        if self.is_running():
            return
        self._cancel.clear()
        self._thread = threading.Thread(
            target=self._run,
            args=(mode, target_text, image_bytes),
            daemon=True,
        )
        self._thread.start()

    def _run(self, mode, target_text, image_bytes):
        try:
            if mode == "image":
                b64 = base64.b64encode(image_bytes).decode("ascii")
                parts = [
                    {"inlineData": {"mimeType": "image/jpeg", "data": b64}},
                    {"text": "Giải đề trong ảnh."},
                ]
            else:
                parts = [{"text": target_text}]

            user_content = {"role": "user", "parts": parts}
            req_contents = self.chat_contents + [user_content]

            full_text = stream_gemini(
                API_KEY,
                req_contents,
                cancel_event=self._cancel,
                on_chunk=lambda t: self.ui_queue.put(("chunk", t)),
            ).strip()

            if self._cancel.is_set():
                return

            if full_text:
                # Thay thế dữ liệu ảnh cũ bằng nhãn ngắn để không tốn TPM ở các lượt hỏi sau
                stored_parts = (
                    [{"text": "[Ảnh đề trước]"}] if mode == "image" else parts
                )
                self.chat_contents.append({"role": "user", "parts": stored_parts})
                self.chat_contents.append({"role": "model", "parts": [{"text": full_text}]})
                del self.chat_contents[:-(MAX_CHAT_TURNS * 2)]

            self.ui_queue.put(("done", None))
        except Exception as e:
            if not self._cancel.is_set():
                self.ui_queue.put(("error", f"Lỗi: {str(e)[:300]}"))

    def stop(self):
        self._cancel.set()


class KeyboardListener:
    TAP_MAX = 0.6
    ALIASES = {
        "escape": "esc", "left arrow": "left", "right arrow": "right",
        "left control": "left ctrl", "right control": "right ctrl",
        "left menu": "left alt", "right menu": "right alt",
    }

    def __init__(self, ui_queue):
        self.ui_queue = ui_queue
        self.muted = False
        self.held = {}
        self.dirty = set()

    @classmethod
    def key_name(cls, e):
        n = (e.name or "").lower()
        n = cls.ALIASES.get(n, n)
        if n in ("shift", "ctrl", "alt"):
            n = ("left " if e.scan_code in (42, 29, 56) else "right ") + n
        return n

    def handle(self, e):
        if self.muted:
            return
        now = time.time()
        name = self.key_name(e)

        if e.event_type == keyboard.KEY_DOWN:
            self.held = {k: t for k, t in self.held.items() if now - t < 30}
            if name in self.held:
                return
            alone = not self.held
            if not alone:
                self.dirty.update(self.held)
                self.dirty.add(name)
            self.held[name] = now
            if alone:
                action = {"esc": "quit", "left": "prev", "right": "next"}.get(name)
                if action:
                    self.ui_queue.put(("action", action))
        else:
            t = self.held.pop(name, None)
            was_dirty = name in self.dirty
            self.dirty.discard(name)
            if t is None or was_dirty or now - t > self.TAP_MAX:
                return
            action = {
                "left shift": "toggle",
                "left ctrl": "text",
                "left alt": "capture",
                "right shift": "newchat",
            }.get(name)
            if action:
                self.ui_queue.put(("action", action))

    def start(self):
        keyboard.hook(self.handle)


class AnswerBox:
    def __init__(self):
        if sys.platform == "win32":
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
        self.ui_queue = queue.Queue()
        self.current_answer = ""
        self.current_label = ""
        self.history = []
        self.view_index = None
        self._visible = False
        self._drag_offset = None
        self._use_layered = TRANSPARENT_BG and sys.platform == "win32"
        self._renderer = _LayeredRenderer() if self._use_layered else None
        self._last_body = "Đang chờ..."
        self._last_header = ""
        self._last_kind = "status"
        self._scroll_y = 0
        self._max_scroll_y = 0
        self._opacity = OPACITY_IDLE

        self.root = tk.Tk()
        self._init_ui()

        self.ai_worker = AIWorker(self.ui_queue)
        self.kb_listener = KeyboardListener(self.ui_queue)
        self.kb_listener.start()

        self.root.after(30, self._poll_queue)

    def _init_ui(self):
        p = PALETTE.get(THEME, PALETTE["dark"])
        self.theme = p

        r = self.root
        r.overrideredirect(True)
        r.attributes("-topmost", True)

        sw = r.winfo_screenwidth()
        sh = r.winfo_screenheight()
        x = sw - BOX_W - 20
        y = sh - BOX_H - 60
        r.geometry(f"{BOX_W}x{BOX_H}+{x}+{y}")

        if self._use_layered:
            r.configure(bg="#000000")
            self.text = None
            r.bind("<Enter>", self._on_enter)
            r.bind("<Leave>", self._on_leave)
            r.bind("<ButtonPress-1>", self._start_drag)
            r.bind("<B1-Motion>", self._do_drag)
            r.bind("<ButtonRelease-1>", self._stop_drag)
            r.bind("<MouseWheel>", self._on_wheel)
        else:
            r.attributes("-alpha", OPACITY_IDLE)
            r.configure(bg=p["border"])
            inner = tk.Frame(r, bg=p["bg"])
            inner.pack(fill="both", expand=True, padx=1, pady=1)

            self.text = tk.Text(
                inner,
                bg=p["bg"],
                fg=p["text"],
                font=(FONT_FAMILY, max(FONT_SIZE - 3, 9)),
                wrap="word",
                bd=0,
                highlightthickness=0,
                padx=10,
                pady=8,
                cursor="arrow",
                exportselection=False,
            )
            self.text.pack(fill="both", expand=True)
            self.text.tag_configure("header", foreground=p["header"], font=(FONT_FAMILY, max(FONT_SIZE - 4, 8)))
            self.text.tag_configure("answer", foreground=p["text"])
            self.text.tag_configure("status", foreground=p["dim"])
            self.text.tag_configure("error", foreground=p["error"])
            self.text.configure(state="disabled")

            for w in (r, inner, self.text):
                w.bind("<Enter>", self._on_enter)
                w.bind("<Leave>", self._on_leave)
                w.bind("<ButtonPress-1>", self._start_drag)
                w.bind("<B1-Motion>", self._do_drag)
                w.bind("<ButtonRelease-1>", self._stop_drag)
                w.bind("<MouseWheel>", self._on_wheel)

        r.update_idletasks()
        self._apply_noactivate()
        if self._use_layered:
            self._visible = True
            self.show_content("Đang chờ...", kind="status")
            self._visible = False
            self._win_show(0)  # SW_HIDE
        else:
            self.show_content("Đang chờ...", kind="status")
            r.withdraw()
            self._visible = False

    def _win_user32(self):
        user32 = ctypes.windll.user32
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long
        return user32

    def _win_show(self, cmd):
        if sys.platform == "win32":
            self._win_user32().ShowWindow(self._get_hwnd(), cmd)

    def _get_hwnd(self):
        user32 = self._win_user32()
        wid = self.root.winfo_id()
        return user32.GetParent(wid) or wid

    def _apply_noactivate(self):
        if sys.platform != "win32":
            return
        try:
            user32 = self._win_user32()
            hwnd = self._get_hwnd()
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_NOACTIVATE = 0x08000000
            extra = WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | (WS_EX_LAYERED if self._use_layered else 0)
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | extra)
        except Exception:
            pass

    def _render_layered(self, scroll_bottom=False):
        if not self._use_layered or not self._visible:
            return
        self._scroll_y, self._max_scroll_y, _ = self._renderer.render_and_blit(
            self._get_hwnd(), BOX_W, BOX_H,
            self._last_body, self._last_header, self._last_kind,
            self.theme, self._scroll_y, self._opacity, scroll_bottom=scroll_bottom,
        )

    def _on_enter(self, _event):
        self._opacity = OPACITY_HOVER
        if self._use_layered:
            self._render_layered()
        else:
            self.root.attributes("-alpha", OPACITY_HOVER)

    def _on_leave(self, _event):
        self._opacity = OPACITY_IDLE
        if self._use_layered:
            self._render_layered()
        else:
            self.root.attributes("-alpha", OPACITY_IDLE)

    def _show_box(self):
        self._visible = True
        if self._use_layered:
            self._apply_noactivate()
            self._render_layered()
            self._win_show(4)  # SW_SHOWNOACTIVATE
        else:
            self.root.deiconify()
            self._apply_noactivate()
            self.root.attributes("-topmost", True)

    def _hide_box(self):
        self._visible = False
        if self._use_layered:
            self._win_show(0)  # SW_HIDE
        else:
            self.root.withdraw()

    def show_content(self, body, header="", kind="answer", scroll_bottom=False):
        self._last_body = body
        self._last_header = header
        self._last_kind = kind
        if self._use_layered:
            self._render_layered(scroll_bottom=scroll_bottom)
            return
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if header:
            self.text.insert("end", header + "\n", ("header",))
        self.text.insert("end", body, (kind,))
        self.text.configure(state="disabled")
        if scroll_bottom:
            self.text.see("end")

    def _start_drag(self, event):
        self._drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _do_drag(self, event):
        if self._drag_offset:
            dx, dy = self._drag_offset
            self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _stop_drag(self, _event):
        self._drag_offset = None

    def _on_wheel(self, event):
        if self._use_layered:
            step = int(-1 * (event.delta / 120)) * 18
            self._scroll_y = max(0, min(self._max_scroll_y, self._scroll_y + step))
            self._render_layered()
            return "break"
        self.text.yview_scroll(int(-1 * (event.delta / 120)), "units")
        return "break"

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "chunk":
                    self.append_answer(payload)
                elif kind == "done":
                    self.on_finished()
                elif kind == "error":
                    self.show_error(payload)
                elif kind == "action":
                    self._dispatch_action(payload)
        except queue.Empty:
            pass
        self.root.after(30, self._poll_queue)

    def _dispatch_action(self, action):
        if action == "toggle":
            self.toggle_visibility()
        elif action == "capture":
            self.process_capture()
        elif action == "text":
            self.process_text()
        elif action == "newchat":
            self.new_chat()
        elif action == "prev":
            self.step_history(-1)
        elif action == "next":
            self.step_history(+1)
        elif action == "quit":
            self.quit_app()

    def begin_query(self, label):
        self.current_answer = ""
        self.current_label = label
        self.view_index = None

    def ask_ai(self, mode, text="", image_bytes=b""):
        suffix = " (nối tiếp)" if self.ai_worker.chat_contents else ""
        self.show_content(f"Đang hỏi Gemini{suffix}...", kind="status")
        self.ai_worker.start(mode, target_text=text, image_bytes=image_bytes)

    def process_capture(self):
        if self.ai_worker.is_running():
            return
        self.begin_query("Ảnh chụp màn hình")
        self._hide_box()
        self.root.after(120, self.grab_and_ask)

    def grab_and_ask(self):
        try:
            img = ImageGrab.grab()
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.thumbnail((IMG_MAX_SIDE, IMG_MAX_SIDE))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=IMG_JPEG_QUALITY)
            img_bytes = buf.getvalue()
        except Exception as e:
            self._show_box()
            self.show_error(f"Lỗi chụp màn hình: {e}")
            return
        self._show_box()
        self.ask_ai("image", image_bytes=img_bytes)

    def process_text(self):
        if self.ai_worker.is_running():
            return
        self.begin_query("")
        try:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        except ValueError:
            pass
        self.kb_listener.muted = True
        if not _win_clear_clipboard():
            self.root.clipboard_clear()
            self.root.update()
        # Chờ nhả hẳn Left Ctrl rồi mới gửi Ctrl+C, chưa hiện ô để khỏi cướp focus trình duyệt
        self.root.after(50, self._send_copy)
        self.root.after(230, lambda: self.start_text_ai(retries=1))
        self.root.after(600, self.unmute_keyboard)

    def _send_copy(self):
        keyboard.send("ctrl+c")

    def unmute_keyboard(self):
        self.kb_listener.muted = False
        try:
            signal.signal(signal.SIGINT, signal.default_int_handler)
        except ValueError:
            pass

    def start_text_ai(self, retries=0):
        if sys.platform == "win32":
            copied_text = _win_get_clipboard().strip()
        else:
            try:
                copied_text = self.root.clipboard_get().strip()
            except tk.TclError:
                copied_text = ""
        if not copied_text and retries > 0:
            self.root.after(160, lambda: self.start_text_ai(retries=retries - 1))
            return
        self._show_box()
        if not copied_text:
            self.show_content("Chưa copy được văn bản! Hãy bôi đen chữ rồi nhấn nhả Left Ctrl.", kind="status")
            return
        self.current_label = copied_text[:30].replace("\n", " ")
        self.ask_ai("text", text=copied_text)

    def new_chat(self):
        if self.ai_worker.is_running():
            return
        self.ai_worker.chat_contents.clear()
        self.view_index = None
        self.show_content("Cuộc trò chuyện mới. Câu hỏi tiếp theo sẽ không dùng ngữ cảnh cũ.", kind="status")
        self._show_box()

    def append_answer(self, chunk_text):
        self.current_answer += chunk_text
        self.show_content(self.current_answer, kind="answer", scroll_bottom=True)

    def on_finished(self):
        if self.current_answer.strip():
            self.history.append((self.current_label, self.current_answer))
            del self.history[:-MAX_HISTORY]
            self.view_index = len(self.history) - 1

    def show_error(self, error_text):
        self.current_answer = ""
        self.show_content(error_text, kind="error")

    def step_history(self, delta):
        if not self._visible or self.ai_worker.is_running() or not self.history:
            return
        i = self.view_index if self.view_index is not None else len(self.history)
        i = max(0, min(len(self.history) - 1, i + delta))
        self.view_index = i
        label, answer = self.history[i]
        self._scroll_y = 0
        self.show_content(answer, header=f"‹ {i + 1}/{len(self.history)} › {label}", kind="answer")
        if self.text is not None:
            self.text.yview_moveto(0.0)

    def toggle_visibility(self):
        if self._visible:
            self._hide_box()
        else:
            self._show_box()

    def quit_app(self):
        self.ai_worker.stop()
        self.history.clear()
        self.ai_worker.chat_contents.clear()
        keyboard.unhook_all()
        try:
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if "--encrypt" in sys.argv:
        _cli_encrypt(save="--save" in sys.argv)
        sys.exit(0)
    if not API_KEY and not _load_backup_config()[1]:
        try:
            API_KEY = _load_api_key(interactive=True)
        except ValueError as e:
            print(e)
            sys.exit(1)
    if not API_KEY and not _load_backup_config()[1]:
        print("Chưa có GEMINI_API_KEY.")
        sys.exit(1)
    AnswerBox().run()