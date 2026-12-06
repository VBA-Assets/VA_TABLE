"""図（セルの中の写真など。2026-12-06 班長指示。検討_図の挿入.md）の試験。字・画像はすべて架空のもの。"""
import io
from tkinter import filedialog, messagebox

import pytest
from PIL import Image

from va_table import clipboard, filtering, images, vatb
from va_table.book import Book, Sheet, fit_picture
from va_table.pdfimages import read_images
from va_table.session import Session

RED = (220, 20, 20)


def _png(size=(300, 200), color=RED, **info):
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    if info:
        from PIL.PngImagePlugin import PngInfo
        meta = PngInfo()
        for k, v in info.items():
            meta.add_text(k, v)
        im.save(buf, "PNG", pnginfo=meta)
    else:
        im.save(buf, "PNG")
    return buf.getvalue()


def _picture(size=(300, 200), color=RED):
    return images.from_bytes(_png(size, color))


# ---------- 取り込み（VA Document から写した部分） ----------

def test_import_strips_metadata():
    """取り込むときに、PNG の文字の欄（作成者・パス）と JPEG の EXIF を除く。透過は白地に重ねる。"""
    data = _png(Author="KakuuTaro", Comment="C:/Users/kakuu/secret.png")
    pic = images.from_bytes(data)
    assert b"KakuuTaro" not in pic.data and b"secret" not in pic.data and pic.size == (300, 200)
    im = Image.new("RGB", (40, 20), RED)
    exif = Image.Exif()
    exif[0x013B] = "KakuuTaro"          # 作成者
    exif[0x0112] = 6                    # 向き（右へ 90 度）
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif.tobytes())
    pic = images.from_bytes(buf.getvalue())
    assert b"KakuuTaro" not in pic.data and pic.size == (20, 40)
    with pytest.raises(images.NotImage):
        images.from_bytes(b"not an image")


# ---------- 置き方（book.py） ----------

def test_fit_picture_keeps_ratio_and_centres():
    """範囲の全体に、縦横の比を保って収まるいちばん大きい大きさで、中央に置く（端から IMAGE_PADDING_MM を除く）。"""
    x0, y0, x1, y1 = fit_picture((0, 0, 40, 20), 300, 200, padding=0)
    assert (round(x1 - x0, 6), round(y1 - y0, 6)) == (30, 20) and (x0, y0) == (5, 0)
    x0, y0, x1, y1 = fit_picture((10, 10, 30, 50), 100, 100, padding=1)
    assert (x1 - x0, y1 - y0) == (18, 18) and (x0 + x1) / 2 == 20 and (y0 + y1) / 2 == 30


def test_put_replace_remove_and_shift():
    s = Sheet()
    assert not s.has_content()
    s.put_image((2, 1, 4, 2), 1)
    assert s.has_content() and s.used_size() == (5, 3)
    s.put_image((4, 2, 5, 3), 2)        # かかる図は取り替える（Excel の［セルに配置］と同じ）
    assert s.images == [(4, 2, 5, 3, 2)]
    s.put_image((0, 0, 0, 0), 3)
    assert s.images_in([(5, 3, 5, 3)]) == [(4, 2, 5, 3, 2)]     # 範囲の中の1つのセルでもかかる
    s.insert_rows(1, 2)
    s.insert_cols(0, 1)
    assert s.images == [(6, 3, 7, 4, 2), (0, 1, 0, 1, 3)]
    s.delete_rows(6, 1)                 # 範囲の中の行を消すと、範囲を縮める
    assert s.images == [(6, 3, 6, 4, 2), (0, 1, 0, 1, 3)]
    s.delete_cols(1, 1)                 # 範囲の列がすべて消えたら、図も消す
    assert s.images == [(6, 2, 6, 3, 2)]
    assert s.remove_images([(6, 3, 6, 3)]) == 1 and not s.images
    book = Book([Sheet(name="甲", images=[(0, 0, 0, 0, 4)]), Sheet(name="乙", images=[(1, 1, 1, 1, 7)])])
    assert book.image_numbers() == {4, 7}


# ---------- 構文ファイル（vatb.py） ----------

def test_vatb_image_lines():
    s = Sheet(name="シート1")
    s.put_image((2, 1, 4, 2), 1)
    s.put_image((7, 0, 7, 0), 12)
    lines = vatb.sheet_lines(s)
    assert "[IMAGE] 1 B3:C5" in lines and "[IMAGE] 12 A8" in lines
    book, unknown = vatb.parse_book(lines + ["[IMAGE] 0 B3", "[IMAGE] 3", "[IMAGE] x B3", "[IMAGE] 4 B3 C4",
                                             "[IMAGE] 5 B300"])
    assert book.sheets[0].images == [(2, 1, 4, 2, 1), (7, 0, 7, 0, 12), (299, 1, 299, 1, 5)]
    assert len(unknown) == 4 and book.sheets[0].rows == 300      # 範囲が表の外なら、行を足す
    assert "[IMAGE]" in vatb.PROMPT and "図そのものは渡していない" in vatb.PROMPT


def test_review_images():
    """AI の回答で、図の行が消えた・今の表にない番号が出た・同じ番号が2か所に出たときは知らせる。範囲が変われば、表の形の
    変わったところとして知らせる。"""
    from va_table.pseudonym import Dictionary
    old = Book([Sheet(name="シート1", images=[(1, 1, 2, 2, 1), (5, 5, 5, 5, 2)])])
    head = vatb.separator_line("ABCDEFGH", 1, vatb.Settings())
    answer = head + "\n[SHEET] シート1\n[IMAGE] 1 B2:C4\n[IMAGE] 3 F6\n[IMAGE] 3 G7\n"
    r = vatb.review(vatb.parse_text(answer), "ABCDEFGH", 1, old, Dictionary())
    assert r.lost_images == [2] and r.new_images == [3] and r.doubled_images == [3]
    assert any("図の位置が変わりました" in t for t in r.structure)


# ---------- PDF・保存・開き直し ----------

def _session_with_image(cfg, rows=None):
    s = Session(cfg)
    sh = s.book.sheets[0]
    sh.set_text(1, 1, "架空太郎")
    s.dictionary.register("架空太郎", "人名", "Ａ")
    s.pseudonymize_book()
    n = s.add_image(_picture())
    sh.put_image((2, 1, 4, 2) if rows is None else rows, n)
    return s, sh, n


def _pixel(pdf_data, page, x_pt, y_pt, scale=2):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_data)
    im = doc[page].render(scale=scale).to_pil().convert("RGB")
    return im.getpixel((round(x_pt * scale), round(y_pt * scale)))


def test_pdf_places_image_under_text(cfg):
    """図は、範囲の中央に置き、字はその上に重ねる（プレビューも保存も同じ）。"""
    s, sh, n = _session_with_image(cfg)
    sh.set_text(3, 1, "架空")          # 図の範囲の中の字
    lay = s.layouts()[0]
    box = sh.image_box(sh.images[0], 300, 200)
    cx, cy = lay.x((box[0] + box[2]) / 2), lay.y((box[1] + box[3]) / 2)
    left_edge = lay.x(sh.range_box(2, 1, 4, 2)[0]) + 0.3       # 図の外（縦横の比を保つので、左右が空く）
    data = s.preview_pdf()
    r, g, b = _pixel(data, 0, cx, lay.y(sh.row_y(2) + 1))
    assert r > 180 and g < 80 and b < 80
    assert _pixel(data, 0, left_edge, cy) == (255, 255, 255)
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as p:
        assert "架空" in p.pages[0].extract_text() and len(p.pages[0].images) == 1
    content = __import__("pypdf").PdfReader(io.BytesIO(data)).pages[0].get_contents().get_data()
    assert content.index(b" Do Q") < content.index(b"BT")       # 図を先に描き、字を後に描く


def test_save_and_reopen_restores_images(cfg, tmp_path):
    s, sh, n = _session_with_image(cfg)
    n2 = s.add_image(_picture((50, 100), (20, 20, 200)))
    sh.put_image((8, 0, 9, 0), n2)
    pdf = tmp_path / "架空の家系図.pdf"
    s.save(pdf)
    text = s.vatb_path.read_text(encoding="utf-8")
    assert "[IMAGE] 1 B3:C5" in text and "[IMAGE] 2 A9:A10" in text and "PNG" not in text
    got = read_images(pdf)
    assert set(got) == {1, 2} and got[1].size == (300, 200) and got[2].size == (50, 100)
    s2 = Session(cfg)
    r = s2.open_pdf(pdf)
    assert r.recovery.exact and not r.messages and not s2.is_modified()
    assert s2.images[1].size == (300, 200) and s2.book.sheets[0].images == sh.images
    assert s2.dictionary.find("〔人名Ａ〕").word == "架空太郎"   # 図は、字の突き合わせに影響しない
    # 構文ファイルで行の順を入れ替えても、番号で正しい図に戻る
    swapped = text.replace("[IMAGE] 1 B3:C5", "[IMAGE] 1 A9:A10").replace("[IMAGE] 2 A9:A10", "[IMAGE] 2 B3:C5")
    s.vatb_path.write_text(swapped, encoding="utf-8")
    s3 = Session(cfg)
    s3.open_pdf(pdf)
    assert s3.book.sheets[0].images == [(8, 0, 9, 0, 1), (2, 1, 4, 2, 2)] and s3.images[2].size == (50, 100)
    # 番号は使い回さない
    assert s3.add_image(_picture()) == 3


def test_open_without_pdf_tells_missing_images(cfg, tmp_path):
    s, sh, n = _session_with_image(cfg)
    pdf = tmp_path / "架空.pdf"
    s.save(pdf)
    s2 = Session(cfg)
    r = s2.open_vatb(s.vatb_path, False)
    assert any("図は戻りません" in m for m in r.messages) and s2.missing_images() == [1]
    data = s2.preview_pdf()             # データのない図は、プレビューで枠だけを出す（字は出さない）
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as p:
        assert not p.pages[0].images and "図" not in p.pages[0].extract_text()
    # PDF にあって構文ファイルにない図
    text = s.vatb_path.read_text(encoding="utf-8").replace("[IMAGE] 1 B3:C5\n", "")
    s.vatb_path.write_text(text, encoding="utf-8")
    s3 = Session(cfg)
    r = s3.open_pdf(pdf)
    assert any("構文ファイルにありません" in m for m in r.messages)


def test_image_in_repeated_title_rows_and_split_pages(cfg, tmp_path):
    """複数ページのとき、繰り返す見出しの行の図は各ページに出し（データは PDF に1つ）、ページの境目にかかる図は、それぞれの
    ページで切って出す。"""
    s, sh, n = _session_with_image(cfg, rows=(0, 0, 0, 1))
    sh.row_heights = [30.0] * 60
    sh.set_text(40, 0, "架空花子")
    sh.title_rows = (0, 0)
    sh.pages_tall = 3
    n2 = s.add_image(_picture((100, 100), (20, 160, 20)))
    lays = s.layouts()
    first_rows = lays[0].row_range
    sh.put_image((first_rows[1] - 1, 2, first_rows[1], 2), n2)     # 1ページ目と2ページ目の境目にかかる
    lays = s.layouts()
    assert len(lays) >= 2
    pdf = tmp_path / "複数.pdf"
    s.save(pdf)
    import pdfplumber
    with pdfplumber.open(pdf) as p:
        counts = [len(page.images) for page in p.pages]
    assert counts[0] == 2 and counts[1] == 2 and all(c >= 1 for c in counts)
    assert set(read_images(pdf)) == {1, 2}


def test_images_below_header_block_filter(cfg):
    s = Session(cfg)
    sh = s.book.sheets[0]
    for r, t in enumerate(("氏名", "架空太郎", "架空花子")):
        sh.set_text(r, 0, t)
    sh.title_rows = (0, 0)
    a = filtering.area(sh)
    sh.images = [(0, 1, 0, 1, 1)]
    assert not filtering.blocking_lines(sh, a)
    sh.images = [(1, 1, 1, 1, 1)]
    assert filtering.blocking_lines(sh, a)


# ---------- 画面 ----------

def test_insert_delete_and_undo_on_screen(app, tmp_path, monkeypatch):
    """［図］でファイルを選んで、選んだ範囲に入れる。Delete で字と一緒に消え、Ctrl+Z で戻る。右クリックの［図を削除］は、
    図だけを消す。"""
    path = tmp_path / "架空の写真.png"
    path.write_bytes(_png())
    monkeypatch.setattr(filedialog, "askopenfilename", lambda **k: str(path))
    g, s = app.grid, app.current_sheet
    s.set_text(2, 1, "架空")
    g.select_range(2, 1, 4, 2)
    app.on_image()
    assert s.images == [(2, 1, 4, 2, 1)] and 1 in app.session.images
    assert "図を B3:C5 に入れました" in app.status.cget("text") and g.body.find_withtag("image")
    assert app.session.is_modified() and "[IMAGE] 1 B3:C5" in app.session.body()
    g.select(3, 2)                      # 範囲の中の1つのセルを選んで Delete
    app.on_delete()
    assert not s.images and s.text(2, 1) == "架空"
    app.on_undo()
    s = app.current_sheet
    assert s.images == [(2, 1, 4, 2, 1)] and app.grid.body.find_withtag("image")
    g.select_range(2, 1, 2, 1)
    app.on_delete()                     # 字と図を一緒に消す
    assert not s.images and not s.text(2, 1)
    app.on_undo()
    s = app.current_sheet
    g.select(4, 2)
    assert app.selected_images()
    app.on_delete_images()
    assert not s.images and s.text(2, 1) == "架空"
    # 読めないファイル
    path.write_bytes(b"not an image")
    shown = []
    monkeypatch.setattr(messagebox, "showerror", lambda *a, **k: shown.append(a[1]))
    app.on_image()
    assert shown and not app.current_sheet.images
    # 離れた範囲を選んでいるときは、入れない
    g.select_range(0, 0, 0, 0)
    g.add_range(5, 5, 5, 5)
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    path.write_bytes(_png())
    app.on_image()
    assert "離れた範囲" in shown[-1] and not app.current_sheet.images


def test_paste_picture_from_clipboard(app, monkeypatch):
    """Ctrl+V：クリップボードに字がなく画像があれば、選んだ範囲に図として入れる。字があれば、いまのとおり字を貼る。"""
    g = app.grid
    g.select_range(1, 1, 2, 2)

    def no_text(widget):
        return None
    monkeypatch.setattr(clipboard, "text", no_text)
    monkeypatch.setattr(clipboard, "pictures", lambda: [_picture()])
    app.on_paste_cells()
    assert app.current_sheet.images == [(1, 1, 2, 2, 1)]
    monkeypatch.setattr(clipboard, "text", lambda widget: "架空\t字")
    g.select(5, 0)
    app.on_paste_cells()
    s = app.current_sheet
    assert s.text(5, 0) == "架空" and s.text(5, 1) == "字" and len(s.images) == 1
    monkeypatch.setattr(clipboard, "text", no_text)
    monkeypatch.setattr(clipboard, "pictures", lambda: [])
    app.on_paste_cells()                # 字も画像もなければ、何もしない
    assert len(app.current_sheet.images) == 1


def test_paste_copied_image_file_not_path(app, monkeypatch):
    """エクスプローラーでコピーした画像ファイル：Tk はパスを字として返すが、パスを貼らずに図を入れる（2026-12-06 班長指摘）。
    画像でないファイルなら、何も貼らずに知らせる。"""
    s, g = app.current_sheet, app.grid
    g.select_range(3, 3, 4, 4)
    monkeypatch.setattr(clipboard, "has_files", lambda: True)
    monkeypatch.setattr(clipboard, "text", lambda widget: "C:/Users/kakuu/架空.png")
    monkeypatch.setattr(clipboard, "pictures", lambda: [_picture()])
    app.on_paste_cells()
    assert (3, 3, 4, 4) in [b[:4] for b in s.images] and s.text(3, 3) == ""
    g.select(8, 0)
    monkeypatch.setattr(clipboard, "pictures", lambda: [])
    before = list(s.images)
    app.on_paste_cells()
    assert s.text(8, 0) == "" and s.images == before and "画像のファイルがありません" in app.status.cget("text")


def test_save_asks_when_image_data_missing(app, tmp_path, monkeypatch):
    s = app.current_sheet
    s.put_image((0, 0, 1, 1), 5)        # データのない図
    app.session.pdf_path = tmp_path / "架空.pdf"
    asked = []
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    assert not app.on_save()
    assert asked and "データのない図" in asked[0] and "図 5" in asked[0]


# ---------- エクスプローラーから落とす（2026-12-06 班長決定） ----------

def _root_xy(g, r, c):
    """セル (r, c) の中央の、画面の上の位置（落としたときの x_root・y_root）。"""
    g.update()
    x0, y0, x1, y1 = g.cell_px(r, c)
    b = g.body
    return (b.winfo_rootx() + int((x0 + x1) / 2 - b.canvasx(0)), b.winfo_rooty() + int((y0 + y1) / 2 - b.canvasy(0)))


def test_drop_targets_registered(app):
    pytest.importorskip("tkinterdnd2")
    assert app.file_drop
    for w in (app.panes, app.grid.body, app.canvas, app.sheet_list):
        assert "<<Drop>>" in w.bind()


def test_drop_image_file(app, tmp_path):
    """画像のファイルを落とす：選んでいる範囲の中なら、その範囲に入れる。範囲の外なら、落とした所のセル1つを選んで入れる。
    テーブルの外（プレビューなど）に落としたら、選んでいる範囲に入れる。"""
    from va_table import file_ops
    png = tmp_path / "架空 の写真.png"           # 空白を含む名前（tkdnd は {} で囲む）
    png.write_bytes(_png())
    s, g = app.current_sheet, app.grid
    g.select_range(1, 1, 3, 3)
    app.on_dropped(file_ops.dropped_paths(f"{{{png}}}"), g.body, *_root_xy(g, 2, 2))
    assert s.images == [(1, 1, 3, 3, 1)]
    app.on_dropped([str(png)], g.body, *_root_xy(g, 6, 4))
    assert (6, 4, 6, 4) in [b[:4] for b in s.images] and g.selection() == (6, 4, 6, 4)
    g.select_range(8, 0, 9, 1)
    app.on_dropped([str(png)], app.canvas, 0, 0)
    assert (8, 0, 9, 1) in [b[:4] for b in s.images]
    app.on_undo()
    assert (8, 0, 9, 1) not in [b[:4] for b in app.current_sheet.images]     # Ctrl+Z で戻せる


def test_drop_image_into_one_of_several_ranges(app, tmp_path):
    """Ctrl で離れた範囲を選んでいるときは、落とした所を含む範囲に入れる。"""
    png = tmp_path / "架空.png"
    png.write_bytes(_png())
    g = app.grid
    g.select_range(1, 1, 2, 2)
    g.add_range(5, 5, 6, 6)
    app.on_dropped([str(png)], g.body, *_root_xy(g, 1, 2))
    assert app.current_sheet.images == [(1, 1, 2, 2, 1)]


def test_drop_other_files(app, tmp_path, monkeypatch):
    """画像のないときは開く（1つだけ）。2つ以上・フォルダは開かずに知らせる。画像と一緒なら、画像を入れる。"""
    shown, opened = [], []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    monkeypatch.setattr(app, "open_path", lambda p, confirmed=False: opened.append(p))
    csv = tmp_path / "架空.csv"
    csv.write_text("a,b", encoding="utf-8")
    png = tmp_path / "架空.png"
    png.write_bytes(_png())
    app.on_dropped([str(csv), str(csv)])
    app.on_dropped([str(tmp_path)])
    assert len(shown) == 2 and "1つだけ" in shown[0] and "フォルダ" in shown[1] and not opened
    app.on_dropped([str(csv)])
    assert opened == [csv]
    app.on_dropped([str(csv), str(png)])
    assert len(app.current_sheet.images) == 1 and opened == [csv]


def test_drop_refused_while_filtered(app, tmp_path, monkeypatch):
    png = tmp_path / "架空.png"
    png.write_bytes(_png())
    shown = []
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: shown.append(a[1]))
    app.current_sheet.hidden = {3}
    app.on_dropped([str(png)])
    assert shown and "フィルタ" in shown[0] and not app.current_sheet.images
    app.current_sheet.hidden = set()


def test_dropped_paths_keep_backslashes():
    from va_table import file_ops
    assert file_ops.dropped_paths(r"{C:\Users\a b\架空.png} C:\x\y.vatb") == [r"C:\Users\a b\架空.png", r"C:\x\y.vatb"]
