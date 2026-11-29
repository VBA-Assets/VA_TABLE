"""セル・表題・ヘッダー・フッターの字を、箱の中に組む（PDF と画面で共通）。字の幅は measure.width(字, 大きさ, 太字) で
測る。長さの単位は呼ぶ側に合わせる（PDF はポイント、画面は画素）。行頭の記号で左・中央・右の配置とインデントを決める
（marks.py）。"""
from dataclasses import dataclass

from . import marks
from .doctypes import TITLE_CENTER

CELL_PADDING = 2.0              # セルの左右の内側の余白（縮める前。ポイント）
LINE_GAP = 1.25                 # 行送り（字の大きさの倍）
ASCENT = 0.86                   # 基準線から字の上端まで（字の大きさの倍。ＭＳ 明朝・IPA明朝）


@dataclass
class Glyph:
    ch: str
    x: float
    y: float                    # 基準線（ページの上から）
    size: float
    bold: bool = False
    dots: bool = False
    highlight: bool = False
    pseudonym: bool = False
    index: int = 0              # 記号を除いた字（marks.plain）の何字目か


def _atoms(body, size, measure):
    """字を、折り返しの単位（1字、または均等割付の一続き）に分ける。[(幅, [(字, Run, 何字目)], 割付か)] の段落のリスト。"""
    paragraphs = [[]]
    index = 0
    for run in marks.runs(body):
        if run.distribute:
            chars = []
            for ch in run.text:
                chars.append((ch, run, index))
                index += 1
            paragraphs[-1].append((run.distribute * size, chars, True))
            continue
        for ch in run.text:
            if ch == "\n":
                paragraphs.append([])
            else:
                paragraphs[-1].append((measure.width(ch, size, run.bold), [(ch, run, index)], False))
            index += 1
    return paragraphs


def wrap_atoms(atoms, width):
    """単位を、幅 width に収まる行に分ける（字の途中では切らない。1つで幅を超える単位は、そのまま1行に置く）。"""
    lines, current, used = [], [], 0.0
    for atom in atoms:
        w = atom[0]
        if current and used + w > width + 1e-6:
            lines.append(current)
            current, used = [], 0.0
        current.append(atom)
        used += w
    lines.append(current)
    return lines


def paddings(lead, size, padding, doc_type):
    """字の左右の余白（行頭の記号のインデントと、表題のインデント）。doc_type は、表題を組むときだけ渡す（セルの字は None）。"""
    left, right = padding + lead.indent * size, padding
    if doc_type is not None and lead.align == marks.TITLE:
        left += doc_type.title_indent * size
        right += doc_type.title_indent * size
    return left, right


def text_lines(body, width, size, measure, wrap):
    """記号を除く前の本文を、行に分ける（wrap が偽なら、セルの中の改行だけで分ける）。"""
    lines = []
    for para in _atoms(body, size, measure):
        lines += wrap_atoms(para, width) if wrap else [para]
    return lines


def count_lines(text, box_width, size, padding, measure, wrap):
    """セルの字（記号入り）が、幅 box_width の箱で何行になるか（layout_text と同じ分け方）。"""
    lead = marks.split_lead(text)
    left, right = paddings(lead, size, padding, None)
    return len(text_lines(lead.body, max(box_width - left - right, size), size, measure, wrap))


def layout_text(text, box, size, padding, measure, doc_type=None, glyph_index_offset=0, wrap=True):
    """字（記号入り）を、箱 (左, 上, 右, 下) の中に組み、[Glyph] を返す。上下の中央に置く。wrap が偽なら、箱の幅で
    折り返さない（セルの中の改行だけで行を分け、配置に合わせて箱の外へはみ出す。Excel の「文字列を折り返す」を外したとき）。"""
    lead = marks.split_lead(text)
    x0, y0, x1, y1 = box
    align = lead.align
    left_pad, right_pad = paddings(lead, size, padding, doc_type)
    if align == marks.TITLE:
        # 表題の配置は文書の種類で決まる。セルの字の :=: は、中央とする。公用文・契約書1の「両端揃え」は、VA Document・Word と
        # 同じく、段落の最後の行（表題は1行）は字の間を広げず、インデントの位置に左をそろえる（2026-11-29 班長指摘。それまでは、
        # 字の間を広げて両端にそろえていた）
        align = marks.CENTER if doc_type is None or doc_type.title_align == TITLE_CENTER else marks.LEFT
    width = max(x1 - x0 - left_pad - right_pad, size)
    lines = text_lines(lead.body, width, size, measure, wrap)
    step = size * LINE_GAP
    total = step * len(lines)
    top = y0 + (y1 - y0 - total) / 2
    glyphs = []
    for k, line in enumerate(lines):
        baseline = top + step * k + (step - size) / 2 + size * ASCENT
        used = sum(a[0] for a in line)
        if align == marks.CENTER:
            x = x0 + left_pad + (width - used) / 2
        elif align == marks.RIGHT:
            x = x1 - right_pad - used
        else:
            x = x0 + left_pad
        for w, chars, distributed in line:
            if distributed:
                widths = [measure.width(ch, size, run.bold) for ch, run, _ in chars]
                if len(chars) == 1:
                    positions = [x + (w - widths[0]) / 2]
                else:
                    spread = (w - sum(widths)) / (len(chars) - 1)
                    positions, px = [], x
                    for cw in widths:
                        positions.append(px)
                        px += cw + spread
                for (ch, run, i), px in zip(chars, positions):
                    glyphs.append(Glyph(ch, px, baseline, size, run.bold, run.dots, run.highlight,
                                        index=glyph_index_offset + i))
            else:
                ch, run, i = chars[0]
                glyphs.append(Glyph(ch, x, baseline, size, run.bold, run.dots, run.highlight,
                                    index=glyph_index_offset + i))
            x += w
    return glyphs
