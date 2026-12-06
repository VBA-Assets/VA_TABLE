"""クリップボードを読む所（2026-12-06 のリファクタリング。それまでは images・table_ops・ai_ops に分かれていた）。
VA Document の clipboard.py から写した。違いは、HTML を読む関数（html）を除いたこと（VA Table は書式を貼らない）と、
説明の字（貼り方は table_ops・image_ops）だけで、ほかは変えない（直すときは、VA Document の同じ部品との違いを確かめる）。

貼り付けで、クリップボードの何を先に見るかの決まり（peek が判定する。貼り方は table_ops.on_paste_cells・image_ops.paste_picture）：
1 エクスプローラーでコピーしたファイル（CF_HDROP）：画像のファイルなら図として入れ、画像でないファイルなら何も貼らずに
  知らせる。Windows の Tk（8.6.15）はファイルのコピーをパスの字として返すが、パスは字として貼らない（パスに利用者の名前
  などが入る。字を先に見ていたため、画像ファイルをコピーして Ctrl+V を押すとパスが入った。2026-12-06 班長指摘）。
2 字：字と画像の両方があるとき（Excel・Word からのコピー）も、字を貼る（VA Document の 2026-10-29 班長決定と同じ）。
3 画像（字がないとき）：Win+V で選んだ画像も、Windows が置き直してから Ctrl+V を送るので、ここを通る。

・クリップボードは、利用者が押したとき（Ctrl+V・［貼り付け］）だけ読む。見張ったり覗いたりしない。
・読んだものはメモリの中だけで扱い、一時ファイルを作らない。
・AI の回答の［貼り付け］（ai_ops.on_import）は、字だけを text で読む。
・試験では、has_files・text・pictures を差し替えて、利用者の PC のクリップボードに左右されないようにする（tests\\conftest.py）。
"""
import ctypes
import sys
import tkinter as tk
from dataclasses import dataclass

from PIL import ImageGrab

from . import images

FILES = "files"     # エクスプローラーでコピーしたファイル
TEXT = "text"       # 字（Content.text に入れる）
OTHER = "other"     # ファイルも字もない（画像があるかもしれない。pictures で読む）

_CF_HDROP = 15


@dataclass(frozen=True)
class Content:
    """クリップボードに何があるか（決まりの順で、最初に当たったもの）。"""
    kind: str
    text: str = ""


def peek(widget):
    """クリップボードに何があるかを、決まりの順（この部品の説明の1〜3）で判定する。widget は字を読むための Tk の部品。
    画像は、ここでは読まない（重いので、要るときに pictures で読む）。"""
    if has_files():
        return Content(FILES)
    clip = text(widget)
    if clip:
        return Content(TEXT, clip)
    return Content(OTHER)


def has_files():
    """クリップボードに、エクスプローラーでコピーしたファイル（CF_HDROP）があるか。Windows だけ（Mac は常に False）。"""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.user32.IsClipboardFormatAvailable(_CF_HDROP))
    except (AttributeError, OSError):
        return False


def text(widget):
    """クリップボードの字（なければ None）。clipboard_get ではなく selection_get で読む：Tk の clipboard_get は、
    アプリ自身がクリップボードに置いた約 4000 バイトを超える文章を読み戻すと、その区切りで日本語の字が化ける
    （Tk 8.6.15。2026-10-29 に VA Document で確かめた。ほかのアプリから写した文章は化けない）。"""
    try:
        return widget.selection_get(selection="CLIPBOARD")
    except tk.TclError:
        return None



def pictures():
    """クリップボードの画像を読む。画像があれば [Picture]、画像ファイルをコピーしたもの（エクスプローラーでコピーした
    ファイル）なら、そのうちの画像ファイルの [Picture]、なければ []。取り込み（付加情報を除いて作り直す）は images。
    Windows ではメモリの中で読み（PNG か DIB）、Mac では osascript の出力から読む。どちらも一時ファイルを作らない。"""
    try:
        got = ImageGrab.grabclipboard()
    except Exception:
        return []
    if got is None:
        return []
    if isinstance(got, list):
        out = []
        for path in got:
            try:
                out.append(images.from_file(path))
            except (OSError, images.NotImage):
                continue        # 画像でないファイルは入れない
        return out
    return [images.from_image(got, jpeg=False)]
