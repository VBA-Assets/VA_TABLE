"""セルの字の記号（VA Document と同じ記号。ここに読み取り方をまとめ、画面・PDF・構文ファイルの確かめは、ここの定義を使う）。

行頭の記号（記号の後に半角空白）：
  :=: VA Document の表題の記号。VA Table の表題は、表の外のシートの字（book.Sheet.title。配置は文書の種類で決まる）で、
      セルの字の :=: は中央と同じにする
  :-: 中央　　--: 右　　:-- 左（記号のないときと同じ）
  ->2 左インデント（数字が全角の字数）
字の記号：
  **語** 太字（ゴシック）　*語* 傍点　***語*** 太字と傍点　==語== 蛍光ペン（プレビューだけ。PDF・印刷には出ない）
  [語]{5} 均等割付（「語」を5字の幅に割り付ける）
セルの中の改行は、字の中の改行（\\n）で持つ（構文ファイルでは <br> と書く。vatb.py）。
"""
import re
from dataclasses import dataclass

TITLE, CENTER, RIGHT, LEFT = ":=: ", ":-: ", "--: ", ":-- "
ALIGN_MARKS = (TITLE, CENTER, RIGHT, LEFT)
INDENT_RE = re.compile(r"->(\d{1,2}) ")
_LEAD_RE = re.compile(r"^(?:(:=: |:-: |--: |:-- )|->(\d{1,2}) )")
_INLINE_RE = re.compile(r"\[([^\[\]\n]+)\]\{(\d{1,2})\}|\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|\*(.+?)\*|==(.+?)==")


@dataclass
class Lead:
    align: str = ""       # ALIGN_MARKS のいずれか（なければ ""）
    indent: int = 0       # 左インデント（全角の字数）
    body: str = ""        # 記号の後ろの字


@dataclass(frozen=True)
class Run:
    """字の一続き（同じ書式の字）。distribute は均等割付の字数（なければ 0）。"""
    text: str
    bold: bool = False
    dots: bool = False
    highlight: bool = False
    distribute: int = 0


def split_lead(text):
    """行頭の記号を読む（配置とインデントは、どちらが先でもよい）。"""
    lead = Lead()
    rest = text
    for _ in range(2):
        m = _LEAD_RE.match(rest)
        if not m:
            break
        if m.group(1) and not lead.align:
            lead.align = m.group(1)
        elif m.group(2) and not lead.indent:
            lead.indent = int(m.group(2))
        else:
            break
        rest = rest[m.end():]
    lead.body = rest
    return lead


def join_lead(align, indent, body):
    """行頭の記号を付けた字を作る（配置、インデントの順）。左揃え（:-- ）は付けない。"""
    head = align if align and align != LEFT else ""
    if indent:
        head += f"->{indent} "
    return head + body


def runs(body, bold=False, dots=False, highlight=False):
    """字の記号を読み、Run の並びにする（記号は除く）。閉じていない記号は、字のまま残す。"""
    out = []
    pos = 0
    for m in _INLINE_RE.finditer(body):
        if m.start() > pos:
            out.append(Run(body[pos:m.start()], bold, dots, highlight))
        if m.group(1) is not None:
            plain = "".join(r.text for r in runs(m.group(1), bold, dots, highlight))
            out.append(Run(plain, bold, dots, highlight, int(m.group(2))))
        elif m.group(3) is not None:
            out += runs(m.group(3), True, True, highlight)
        elif m.group(4) is not None:
            out += runs(m.group(4), True, dots, highlight)
        elif m.group(5) is not None:
            out += runs(m.group(5), bold, True, highlight)
        else:
            out += runs(m.group(6), bold, dots, True)
        pos = m.end()
    if pos < len(body):
        out.append(Run(body[pos:], bold, dots, highlight))
    return [r for r in out if r.text]


def mark_positions(text):
    """字（記号入り）のうち、記号の字の位置（0 から）の集まり。表の［マークダウン］を出すときに、記号の字だけを青くするために使う
    （行頭の配置・インデントの記号と、** * == [ ]{5} の囲み。runs と同じ読み方で、閉じていない記号は字として扱う）。"""
    out = set()
    lead = split_lead(text)
    start = len(text) - len(lead.body)
    out.update(range(start))

    def walk(body, offset):
        for m in _INLINE_RE.finditer(body):
            a, b = m.start() + offset, m.end() + offset
            if m.group(1) is not None:
                inner = m.start(1) + offset
                out.add(a)                                  # [
                out.update(range(inner + len(m.group(1)), b))   # ]{5}
                walk(m.group(1), inner)
                continue
            g = next(k for k in (3, 4, 5, 6) if m.group(k) is not None)
            width = m.start(g) - m.start()
            out.update(range(a, a + width))
            out.update(range(b - width, b))
            walk(m.group(g), m.start(g) + offset)
    walk(lead.body, start)
    return out


def plain(text):
    """記号を除いた字（画面の表示・検索・PDF の字との突き合わせに使う）。"""
    return "".join(r.text for r in runs(split_lead(text).body))


def toggle_align(text, align):
    """配置の記号を付け替える。同じ記号がすでにあれば外す。"""
    lead = split_lead(text)
    new = "" if lead.align == align else align
    return join_lead(new, lead.indent, lead.body)


def toggle_indent(text):
    lead = split_lead(text)
    return join_lead(lead.align, 0 if lead.indent else 1, lead.body)


def _wrapped(body, mark):
    return len(body) >= 2 * len(mark) and body.startswith(mark) and body.endswith(mark)


def toggle_wrap(text, mark):
    """セルの字全体（行頭の記号の後ろ）を mark（** * ==）で囲む。すでに囲んであれば外す。空のセルは変えない。"""
    lead = split_lead(text)
    body = lead.body
    if not body:
        return text
    if mark == "*" and _wrapped(body, "**") and not _wrapped(body, "***"):
        new = "*" + body + "*"                                  # 太字に傍点を重ねる（***語***）
    elif mark == "**" and _wrapped(body, "*") and not _wrapped(body, "**"):
        new = "**" + body + "**"
    elif _wrapped(body, mark) and not (mark == "*" and _wrapped(body, "**") and not _wrapped(body, "***")):
        new = body[len(mark):-len(mark)]
    else:
        new = mark + body + mark
    return join_lead(lead.align, lead.indent, new)


def toggle_distribute(text):
    """セルの字全体を均等割付にする（[語]{字数}。字数は字の数。もう一度押すと外す）。"""
    lead = split_lead(text)
    body = lead.body
    m = re.fullmatch(r"\[([^\[\]\n]+)\]\{\d{1,2}\}", body)
    if m:
        new = m.group(1)
    elif body and "\n" not in body:
        new = f"[{body}]{{{len(plain(body))}}}"
    else:
        return text
    return join_lead(lead.align, lead.indent, new)


def wrap_selection(text, start, end, mark):
    """字の start〜end（選んだ所）を mark で囲む。すでに囲んであれば外す（VA Document のエディターと同じ）。"""
    sel = text[start:end]
    if not sel:
        return text, start, end
    before, after = text[:start], text[end:]
    if before.endswith(mark) and after.startswith(mark):
        return before[:-len(mark)] + sel + after[len(mark):], start - len(mark), end - len(mark)
    if _wrapped(sel, mark):
        inner = sel[len(mark):-len(mark)]
        return before + inner + after, start, start + len(inner)
    return before + mark + sel + mark + after, start, end + 2 * len(mark)


def distribute_selection(text, start, end):
    sel = text[start:end]
    m = re.fullmatch(r"\[([^\[\]\n]+)\]\{\d{1,2}\}", sel)
    if m:
        inner = m.group(1)
        return text[:start] + inner + text[end:], start, start + len(inner)
    if not sel or "\n" in sel or "[" in sel or "]" in sel:
        return text, start, end
    new = f"[{sel}]{{{len(sel)}}}"
    return text[:start] + new + text[end:], start, start + len(new)
