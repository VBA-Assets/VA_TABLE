"""組んだページ（layout.PageLayout）を PDF に描いて書き出し、ファイル識別子に文書ID と版を入れる（VA Document の
pdfwriter.py と同じ考え方）。

・太字はゴシックで描く。傍点は字の上の黒丸（図形）、蛍光ペンと仮名化した語の地の色は、プレビューのときだけ塗る。
・罫線とコネクタは線で描く（字ではないので、PDF の字の並びに入らない。recover.py の突き合わせを乱さない）。
・セルの字は、PDF の中で、セルの番地の番号（MCID。行×MCID_COLS＋列）の印を付ける（突き合わせで、セルごとに確実に分ける
  ため。字の位置から推定すると、記号だけのセルが続くときに区切りを取り違えた。2026-11-29）。印は番地だけで、字は入れない。
  繰り返した見出しの字は、「ページの飾り」（Artifact）の印を付ける（突き合わせで数えないため）。
・図（写真など）は、ページの字・罫線の下に敷く。入れる・取り出す・データのない図の枠は pdfimages.py。
・書体は PDF に埋め込む（fonts.py で埋め込みの許可を確かめる）。文書情報と XMP は入れない。
・識別子（トレーラーの /ID）の1つ目と2つ目に「VATB:<文書ID>:<版>」を入れる。
"""
import io
import os
import tempfile

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, ByteStringObject
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from .doctypes import PAGE_NUMBER_BOTTOM_RIGHT, PAGE_NUMBER_NONE, PAGE_NUMBER_TOP_RIGHT, page_number_text, page_size
from .fonts import default_fonts, register_font
from .layout import AREA_FONT_SIZE, REPEAT_KEY, bottom_number_baseline, top_number_baseline
from .lines import DOUBLE_GAP, LINE_STYLES, offset_path, segments
from .sheet_lines import THIN
from .pdfimages import draw_missing, insert_images

DOT_RADIUS = 0.06               # 傍点の黒丸の半径（字の大きさの倍）
DOT_RISE = 0.92                 # 傍点の高さ（基準線から。字の大きさの倍）
HIGHLIGHT_COLOR = (1, 1, 0)     # 蛍光ペンの黄（プレビューだけ）
PSEUDONYM_COLOR = (0xd9 / 255, 0xf2 / 255, 0xd9 / 255)   # 仮名化した語の地の色（プレビューだけ。theme.REGISTERED_BG）
ID_PREFIX = "VATB"
MCID_COLS = 1000                # セルの字の印の番号は、行 × MCID_COLS ＋ 列（book.MAX_COLS より大きいこと）
REGION_EDGE = 1.2               # 複数ページのとき、コネクタを範囲の外に出してよい幅（境目を通る太線・二重線が欠けないように）


def _set_style(c, kind, scale):
    width, dash, double = LINE_STYLES.get(kind, LINE_STYLES[THIN])
    c.setLineWidth(width * max(scale, 0.35))
    c.setDash(list(dash) if dash else [])
    return double


def _polyline(c, page_h, points):
    p = c.beginPath()
    p.moveTo(points[0][0], page_h - points[0][1])
    for x, y in points[1:]:
        p.lineTo(x, page_h - y)
    c.drawPath(p, stroke=1, fill=0)


def _draw_line(c, lay, points, kind):
    double = _set_style(c, kind, lay.scale)
    if double:
        d = DOUBLE_GAP * max(lay.scale, 0.35) / 2
        _polyline(c, lay.page_h, offset_path(points, d))
        _polyline(c, lay.page_h, offset_path(points, -d))
    else:
        _polyline(c, lay.page_h, points)


def draw_page(c, lay, fonts_names, page_no, pages, settings, highlight=False, joined=None, missing=()):
    s = lay.sheet
    if highlight and missing:
        draw_missing(c, lay, missing)
    regular, bold = fonts_names
    # 字は、セル・ヘッダー・フッターごとに描く（折り返さないセルの字は、出してよい範囲で切る。切った字も、PDF の字の並びには
    # 残る〔突き合わせ（recover.py）で使う〕）
    for key, glyphs in lay.cell_glyphs.items():
        clip = lay.clips.get(key)
        again = isinstance(key, tuple) and key[0] == REPEAT_KEY
        c.saveState()
        if clip:
            p = c.beginPath()
            p.rect(clip[0], 0, clip[1] - clip[0], lay.page_h)
            c.clipPath(p, stroke=0, fill=0)
        marked = again or isinstance(key, tuple)
        if again:
            c._code.append("/Artifact BMC")     # 繰り返した見出し（ページの飾り）の印
        elif marked:
            c._code.append(f"/Span <</MCID {key[0] * MCID_COLS + key[1]}>> BDC")     # セルの番地の印
        _draw_glyphs(c, lay, glyphs, regular, bold, highlight)
        if marked:
            c._code.append("EMC")
        c.restoreState()
    joined = {} if joined is None else joined
    if id(s) not in joined:             # 同じシートのページでは、罫線をつないだものを使い回す
        joined[id(s)] = (segments(s.hlines, True, lay.rows, lay.cols), segments(s.vlines, False, lay.rows, lay.cols))
    for part in lay.parts():
        _draw_borders_and_lines(c, part, s, *joined[id(s)])
    _draw_page_number(c, lay, regular, page_no, pages, settings)


def _draw_glyphs(c, lay, glyphs, regular, bold, highlight):
    if highlight:
        for color, attr in ((PSEUDONYM_COLOR, "pseudonym"), (HIGHLIGHT_COLOR, "highlight")):
            c.saveState()
            c.setFillColorRGB(*color)
            for g in glyphs:
                if getattr(g, attr):
                    w = pdfmetrics.stringWidth(g.ch, bold if g.bold else regular, g.size)
                    c.rect(g.x, lay.page_h - g.y - g.size * 0.14, w, g.size, stroke=0, fill=1)
            c.restoreState()
    for g in glyphs:
        c.setFont(bold if g.bold else regular, g.size)
        c.drawString(g.x, lay.page_h - g.y, g.ch)
    dots = [g for g in glyphs if g.dots and not g.ch.isspace()]
    if dots:
        c.saveState()
        c.setFillColorRGB(0, 0, 0)
        for g in dots:
            w = pdfmetrics.stringWidth(g.ch, bold if g.bold else regular, g.size)
            c.circle(g.x + w / 2, lay.page_h - g.y + g.size * DOT_RISE, g.size * DOT_RADIUS, stroke=0, fill=1)
        c.restoreState()


def _draw_borders_and_lines(c, lay, s, across, down):
    """罫線と、コネクタ（家系図の線）を描く。複数ページのシートでは、罫線は、このページの行と列の分だけを描き（境目の線は、
    両方のページに出す）、コネクタは、このページの範囲で切る。"""
    rows, cols = lay.row_range, lay.col_range
    c.saveState()
    c.setLineCap(0)
    for r, c1, c2, kind in across:
        c1, c2 = max(c1, cols[0]), min(c2, cols[1])
        if rows[0] <= r <= rows[1] and c1 < c2:
            y = lay.y(s.row_y(r))
            _draw_line(c, lay, [(lay.x(s.col_x(c1)), y), (lay.x(s.col_x(c2)), y)], kind)
    for col, r1, r2, kind in down:
        r1, r2 = max(r1, rows[0]), min(r2, rows[1])
        if cols[0] <= col <= cols[1] and r1 < r2:
            x = lay.x(s.col_x(col))
            _draw_line(c, lay, [(x, lay.y(s.row_y(r1))), (x, lay.y(s.row_y(r2)))], kind)
    if lay.region:
        x0, y0, x1, y1 = lay.region
        p = c.beginPath()
        p.rect(x0 - REGION_EDGE, lay.page_h - y1 - REGION_EDGE, x1 - x0 + 2 * REGION_EDGE, y1 - y0 + 2 * REGION_EDGE)
        c.clipPath(p, stroke=0, fill=0)
    for k in s.connectors:
        points = [(lay.x(x), lay.y(y)) for x, y in s.connector_path(k)]
        _draw_line(c, lay, points, k.kind)
        if k.cross:                     # 線の中央の×（細線）
            for seg in s.connector_cross(k):
                _draw_line(c, lay, [(lay.x(x), lay.y(y)) for x, y in seg], THIN)
    for d in s.diagonals:               # 斜線は細線で、コネクタと同じく、このページの範囲で切る
        _draw_line(c, lay, [(lay.x(x), lay.y(y)) for x, y in s.diagonal_path(d)], THIN)
    c.restoreState()


def _draw_page_number(c, lay, regular, page_no, pages, settings):
    """ページ番号（ページの最後に描く。突き合わせで、余白の字の終わりから除くため）。"""
    if settings.page_number != PAGE_NUMBER_NONE:
        text = page_number_text(settings.page_number, page_no, pages)
        c.setFont(regular, AREA_FONT_SIZE)
        top, bottom, left, right = lay.margins
        if settings.page_number == PAGE_NUMBER_TOP_RIGHT:
            c.drawRightString(lay.page_w - right, lay.page_h - top_number_baseline(lay), text)
        else:
            y = lay.page_h - bottom_number_baseline(lay)
            if settings.page_number == PAGE_NUMBER_BOTTOM_RIGHT:
                c.drawRightString(lay.page_w - right, y, text)
            else:
                c.drawCentredString(left + (lay.page_w - left - right) / 2, y, text)


def pdf_bytes(layouts, settings, doc_id=None, version=None, fonts=None, highlight=False, images=None):
    """組んだページ（PageLayout のリスト）の PDF を、メモリの中で作って返す（プレビューも、これを使う）。images は
    {番号: images.Picture}（表に置いた図のデータ）。"""
    images = images or {}
    missing = {d[4] for lay in layouts for d in lay.sheet.images} - set(images)
    fonts = fonts or default_fonts()
    buf = io.BytesIO()
    first = layouts[0] if layouts else None
    c = canvas.Canvas(buf, pagesize=(first.page_w, first.page_h) if first else page_size(settings.orientation),
                      invariant=1)
    names = (register_font(*fonts[0]), register_font(*fonts[1]))
    joined = {}
    for n, lay in enumerate(layouts, start=1):
        c.setPageSize((lay.page_w, lay.page_h))
        draw_page(c, lay, names, n, len(layouts), settings, highlight, joined, missing)
        c.showPage()
    c.save()
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(buf.getvalue())))
    writer.metadata = None
    if "/Metadata" in writer._root_object:
        del writer._root_object["/Metadata"]
    if doc_id is not None:
        first_id = f"{ID_PREFIX}:{doc_id}:{int(version):06d}".encode("ascii")
        writer._ID = ArrayObject([ByteStringObject(first_id), ByteStringObject(first_id)])
    insert_images(writer, layouts, images)
    for page in writer.pages:
        page.compress_content_streams()
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def write_pdf(data, path):
    """PDF のバイト列を書き出す（同じフォルダの一時ファイルに書いてから置き換える。途中で止まっても前の版が壊れない）。"""
    fd, tmp = tempfile.mkstemp(suffix=".pdf", dir=os.path.dirname(os.path.abspath(path)))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def read_id(path):
    """PDF の識別子から (文書ID, 版) を読み出す。VA Table の識別子でなければ None。"""
    ids = PdfReader(str(path)).trailer.get("/ID")
    if not ids:
        return None
    try:
        first = ids.get_object()[0].get_object()
        raw = first.original_bytes if hasattr(first, "original_bytes") else bytes(first)
        prefix, doc_id, version = raw.decode("ascii").split(":")
        return (doc_id, int(version)) if prefix == ID_PREFIX else None
    except (ValueError, UnicodeDecodeError, IndexError, TypeError):
        return None
