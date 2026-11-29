"""構文ファイル（記号入り）と PDF（実名入り）を突き合わせて、記号と元の語の対応表を作り直す（VA Document の recover.py と
同じ考え方。対応表はメモリの中だけに持ち、どのファイルにも書かない）。

・PDF の字（pdfplumber）を、セルの番地の印（MCID。pdfwriter が付ける）で、セルごとに分ける。ヘッダー・表題・フッターは、
  印がないので位置で分ける（ヘッダーは上の余白、表題は本文の上の端の1行、フッターは下の余白の字。ページ番号は、ページの
  最後に描いているので、下の余白の字の終わりから除く）。
・セルごとに、構文ファイルの字（記号を除いた字）の記号の所を「何かの字」とした型を作り、PDF の字と比べて、記号の元の語を求める。
・複数ページで繰り返した見出しの字（PDF の中で Artifact の印がある字。pdfwriter）は、数えない。
・構文ファイルを PDF の後に直したセルは、型が合わないので飛ばす。求まらない記号は、画面で利用者に尋ねる。
"""
import re
from dataclasses import dataclass, field

import pdfplumber

from . import marks
from .book import AREAS
from .doctypes import PAGE_NUMBER_NONE, page_number_text
from .layout import AREA_FONT_SIZE, layout_sheet
from .pdfwriter import MCID_COLS, read_id
from .textlayout import LINE_GAP
from .pseudonym import TOKEN_RE, Dictionary, normalize_token, tokens_in
from .vatb import Settings


class PdfMismatch(ValueError):
    """PDF が、構文ファイルと別の文書のもの。"""


@dataclass
class Recovery:
    missing: list = field(default_factory=list)       # 元の語が求まらない記号
    conflicts: dict = field(default_factory=dict)     # 記号 → {語: 数}（違う語が対応した記号）
    exact: bool = False                               # すべてのセルが PDF と合ったか


def _pattern(text):
    """記号入りの字から、記号を「何かの字」にした型と、型の中の記号の順の並びを作る。"""
    parts, tokens, pos, seen = [], [], 0, {}
    for m in TOKEN_RE.finditer(text):
        parts.append(re.escape(text[pos:m.start()]))
        tok = normalize_token(m.group(0))
        if tok in seen:
            parts.append(f"(?P={seen[tok]})")
        else:
            name = f"t{len(seen)}"
            seen[tok] = name
            parts.append(f"(?P<{name}>.+?)")
            tokens.append((tok, name))
        pos = m.end()
    parts.append(re.escape(text[pos:]))
    return re.compile("".join(parts), re.S), tokens


def _sheet_texts(pdf_pages, layouts, settings, first_no, total):
    """1枚のシートの PDF のページ（ページ分けしたときは複数）の字を、セル・ヘッダー・表題・フッターに分けた {鍵: 字}。

    セルの字は、番地の印（MCID）で分ける（隣のページにはみ出した字は、ページの順につなぐ）。ヘッダー・表題・フッターは、
    最初のページのものを、位置で分ける。"""
    out = {}
    for k, (page, lay) in enumerate(zip(pdf_pages, layouts)):
        top, bottom = lay.margins[0], lay.page_h - lay.margins[1]
        title_bottom = top + (AREA_FONT_SIZE * LINE_GAP if lay.sheet.title else 0)
        areas = {}
        for ch in page.chars:
            if ch.get("tag") == "Artifact":         # 繰り返した見出し
                continue
            mcid = ch.get("mcid")
            if mcid is not None:
                key = divmod(mcid, MCID_COLS)
                out[key] = out.get(key, "") + ch["text"]
                continue
            cy = (ch["top"] + ch["bottom"]) / 2
            if cy < top:
                area = "header"
            elif cy > bottom:
                area = "footer"
            elif cy < title_bottom:
                area = "title"
            else:
                continue
            areas[area] = areas.get(area, "") + ch["text"]
        if settings.page_number != PAGE_NUMBER_NONE:
            # ページ番号（ページの最後に描いた字）を、余白の字の終わりから除く
            number = page_number_text(settings.page_number, first_no + k, total).replace(" ", "")
            for area in ("footer", "header"):
                text = areas.get(area, "")
                if text.replace(" ", "").endswith(number):
                    cut, kept = len(number), text
                    while cut and kept:
                        if kept[-1] != " ":
                            cut -= 1
                        kept = kept[:-1]
                    areas[area] = kept.rstrip()
                    break
        if k == 0:
            out.update(areas)
    return out


def rebuild_dictionary(content, pdf_path):
    """構文ファイルの中身（vatb.Content）と PDF から、(Dictionary, Recovery) を作る。PDF が別の文書なら PdfMismatch。"""
    pid = read_id(pdf_path)
    if pid is None or pid[0] != content.doc_id:
        raise PdfMismatch("選んだ PDF は、この構文ファイルの文書のものではありません。")
    d = Dictionary()
    r = Recovery()
    found = {}
    all_ok = True
    settings = content.settings or Settings()
    sheets = content.book.sheets
    plans = [layout_sheet(sheet, {}, settings) for sheet in sheets]      # ページ分けは、字の中身によらない
    total = sum(len(pages) for pages in plans)
    with pdfplumber.open(pdf_path) as pdf:
        if len(pdf.pages) != total:
            all_ok = False
        position = 0
        for sheet, pages in zip(sheets, plans):
            pdf_pages = pdf.pages[position:position + len(pages)]
            if not pdf_pages:
                break
            texts = _sheet_texts(pdf_pages, pages, settings, position + 1, total)
            position += len(pages)
            pseudo = dict(sheet.cells)
            pseudo.update({key: getattr(sheet, key) for key, _ in AREAS if getattr(sheet, key)})
            for key, text in pseudo.items():
                flat = marks.plain(text).replace("\n", "")
                real = texts.get(key, "")
                if not tokens_in(flat):
                    all_ok = all_ok and _same(flat, real)
                    continue
                pattern, tokens = _pattern(flat)
                m = pattern.fullmatch(real)
                if not m:
                    m = pattern.fullmatch(real.replace(" ", "")) if " " not in flat else None
                if not m:
                    all_ok = False
                    continue
                for tok, name in tokens:
                    word = m.group(name)
                    found.setdefault(tok, {})
                    found[tok][word] = found[tok].get(word, 0) + 1
    used = set()
    for _, _, text in content.book.all_texts():
        used.update(tokens_in(text))
    for tok in sorted(used):
        d.note_used(tok)
        words = found.get(tok)
        if not words:
            r.missing.append(tok)
            continue
        if len(words) > 1:
            r.conflicts[tok] = words
            all_ok = False
            continue
        word = next(iter(words))
        if word in d.entries:           # 同じ語が2つの記号に対応した
            r.conflicts[tok] = words
            all_ok = False
            continue
        d.add_known(word, tok)
    r.exact = all_ok and not r.missing
    return d, r


def _same(a, b):
    return a == b or a.replace(" ", "") == b.replace(" ", "")
