"""文書の種類（VA Document と同じ8種類）ごとの、余白・ページ番号・表題の配置。

VA Table では、文書の種類で決まるのは、余白とページ番号（と表題〔:=:〕の配置）だけとする（2026-11-28 班長指示。字の大きさ・
行数などは使わない）。値は VA Document の doctypes.py（VA公用文 cstSettings.bas の値を写したもの）と同じ。
"""
from dataclasses import dataclass

TITLE_CENTER, TITLE_JUSTIFY, TITLE_LEFT = "center", "justify", "left"


@dataclass(frozen=True)
class DocType:
    key: str            # VA Document・VA公用文の文書の種類の名前（Saiban など）
    label: str          # 画面に出す名前
    margins: tuple      # 余白（mm）（上, 下, 左, 右）
    title_align: str    # 表題の配置
    title_indent: int   # 表題のインデント（字。両端揃えのとき前後に空ける字数。表題は1行なので、左にそろう）


DOC_TYPES = {d.key: d for d in (
    DocType("Saiban", "裁判所提出書類", (35, 27, 30, 17.5), TITLE_CENTER, 0),
    DocType("Naiyou", "内容証明", (30, 30, 30, 30), TITLE_CENTER, 0),
    DocType("Kouyou", "公用文", (25, 20, 25, 20), TITLE_JUSTIFY, 3),
    DocType("Keiyaku1", "契約書1（法令型）", (25, 20, 25, 20), TITLE_JUSTIFY, 3),
    DocType("Keiyaku2", "契約書2（実務型）", (25, 25, 25, 25), TITLE_CENTER, 0),
    DocType("Business", "ビジネス文書", (25, 25, 25, 25), TITLE_CENTER, 0),
    DocType("Technical", "技術文書", (25, 25, 25, 25), TITLE_LEFT, 0),
    DocType("Web", "ウェブ文書", (25, 25, 25, 25), TITLE_LEFT, 0),
)}
DEFAULT_DOC_TYPE = "Saiban"

# ページ番号の位置（VA Document と同じ選択肢と呼び方）
PAGE_NUMBER_NONE, PAGE_NUMBER_TOP_RIGHT = "None", "TopRight"
PAGE_NUMBER_BOTTOM_CENTER, PAGE_NUMBER_BOTTOM_CENTER_DECORATED = "BottomCenter", "BottomCenterDecorated"
PAGE_NUMBER_BOTTOM_RIGHT = "BottomRight"
PAGE_NUMBER_LABELS = {PAGE_NUMBER_NONE: "なし", PAGE_NUMBER_TOP_RIGHT: "右上", PAGE_NUMBER_BOTTOM_CENTER: "中下",
                      PAGE_NUMBER_BOTTOM_CENTER_DECORATED: "中下（飾り）", PAGE_NUMBER_BOTTOM_RIGHT: "右下"}

# ページの向き（2026-11-28 班長指示「レイアウトにページの縦と横を設定できるようにする」）
PORTRAIT, LANDSCAPE = "Portrait", "Landscape"
ORIENTATION_LABELS = {PORTRAIT: "縦", LANDSCAPE: "横"}

A4 = (595.2756, 841.8898)       # A4 の幅と高さ（ポイント。縦のとき）
FW_DIGITS = "０１２３４５６７８９"


def page_size(orientation):
    w, h = A4
    return (h, w) if orientation == LANDSCAPE else (w, h)


def page_number_text(style, page, pages):
    """ページ番号の文字列（VA Document・VA公用文と同じ形）。"""
    if style == PAGE_NUMBER_TOP_RIGHT:
        s = "".join(FW_DIGITS[int(d)] for d in str(page))
        return s + ("」" if page == pages else "")
    if style == PAGE_NUMBER_BOTTOM_CENTER_DECORATED:
        return f"- {page} -"
    if style == PAGE_NUMBER_BOTTOM_RIGHT:
        return f"{page}/{pages}"
    return str(page)
