"""マニュアル・記事に載せる画面の画像を撮る（Windows だけ。標準 04「書き方」）。

ウィンドウだけを、題名の欄とメニューを含めて、PrintWindow で撮る（ほかの窓が重なっていても写らない。画面全体は撮らない）。
影の分は、DWM の枠（拡張フレームの境界）で切り抜く。高 DPI の画面でも、実際の画素で撮る。

使い方は2つある。

1. ツールを起動して、最初の画面を撮る：
       python scripts\\capture_window.py docs\\manual\\images\\main.png [--wait 3] [-- 起動のときに渡す引数…]
   設定の場所（%APPDATA%）を一時のフォルダに差し替えて main.py を起動し、そのプロセスのウィンドウが出たら撮って、
   起動したプロセス（PID）だけを止める（標準 02「テスト」。名前で止めない）。

2. 架空のデータを入れた状態を撮る：撮影用のスクリプトの中で画面を組み立て、最後に
       from capture_window import capture_tk
       capture_tk(window, "va-sample.png")
   を呼ぶ（window は Tk のメインウィンドウ）。設定の場所は、スクリプトの初めに一時のフォルダに差し替えておく。
   架空のデータだけを写し、班長のフォルダの場所・名前が写っていないことを、撮った画像で確かめる。

2026-11-19、VA FAX の記事の画像を撮り直したときの部品を、雛形に入れた（Pillow の ImageGrab.grab(window=…) では、
題名の欄とメニューが写らなかった）。
"""
import ctypes
import ctypes.wintypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def _dpi_aware():
    """実際の画素で撮るため、このプロセスを高 DPI に対応させる（座標と大きさが拡大率で丸められないように）。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32)]


def print_window(hwnd):
    """トップレベルのウィンドウ（hwnd）を、題名の欄とメニューを含めて撮り、Pillow の画像で返す。"""
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    win = ctypes.wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(win))
    frame = ctypes.wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(frame), ctypes.sizeof(frame)) != 0:
        frame = win                                   # DWM がないときは、ウィンドウの四角のまま
    w, h = win.right - win.left, win.bottom - win.top
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)                  # PW_RENDERFULLCONTENT（ほかの窓が重なっていても描かせる）
    info = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(info), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)
    image = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
    return image.crop((frame.left - win.left, frame.top - win.top, frame.right - win.left, frame.bottom - win.top))


def capture_tk(window, path):
    """Tk のメインウィンドウを撮って、path に PNG で書く（使い方の2）。"""
    window.update()
    hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
    image = print_window(hwnd)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return image.size


def _window_of(pid):
    """プロセス（pid）の、見えているトップレベルのウィンドウを1つ返す（なければ None）。"""
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
    def each(hwnd, _):
        owner = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found[0] if found else None


def main(argv):
    if sys.platform != "win32":
        raise SystemExit("この道具は Windows だけで動きます。")
    args = list(argv)
    extra = []
    if "--" in args:
        extra = args[args.index("--") + 1:]
        args = args[:args.index("--")]
    wait = 3.0
    if "--wait" in args:
        i = args.index("--wait")
        wait = float(args[i + 1])
        del args[i:i + 2]
    if len(args) != 1:
        raise SystemExit("使い方：python scripts\\capture_window.py <出力の png> [--wait 秒] [-- 起動の引数…]")
    out = Path(args[0])
    _dpi_aware()
    temp = Path(tempfile.mkdtemp(prefix="capture_"))
    env = dict(os.environ, APPDATA=str(temp / "appdata"))   # 班長・利用者の設定に書かない
    proc = subprocess.Popen([sys.executable, str(ROOT / "main.py"), *extra], cwd=ROOT, env=env)
    try:
        deadline = time.monotonic() + 60
        hwnd = None
        while hwnd is None and time.monotonic() < deadline:
            if proc.poll() is not None:
                raise SystemExit("ツールが、画面を出す前に終わりました。")
            time.sleep(0.5)
            hwnd = _window_of(proc.pid)
        if hwnd is None:
            raise SystemExit("時間内に画面が出ませんでした。")
        time.sleep(wait)                              # 描き終わるのを待つ
        image = print_window(hwnd)
        out.parent.mkdir(parents=True, exist_ok=True)
        image.save(out)
        print(f"撮りました：{out}（{image.size[0]}×{image.size[1]}）")
    finally:
        proc.terminate()                              # 起動したプロセスだけを止める（名前で止めない）
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(temp, ignore_errors=True)


if __name__ == "__main__":
    main(sys.argv[1:])
