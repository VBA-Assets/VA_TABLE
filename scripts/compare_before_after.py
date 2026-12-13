"""リファクタリング（動きを変えない作り直し）の前後で、動きが変わっていないかを比べる（2026-12-13）。

使い方（作業フォルダで）： python scripts\\compare_before_after.py d6a3a3e
  直す前のコミットのソースを一時フォルダに取り出し、それと今の src に、種を固定した乱数で同じ操作をさせ、その都度の形（表・構文ファイルの
  字・画面の部品・知らせの文・PDF の画像と字）を1行ずつ書き出して比べる。［書式付き］と［構文］の両方で行う。サンプル\\ があれば、その写しを
  開いて保存し、開き直した形も比べる。食い違いがあれば、初めの数行を出す。

・比べられるのは、両方のソースにある処理だけ。機能を足した・変えたときは、その所が食い違うのが正しい。
・画面の処理の名前（on_wrap など）を変えたら、下の一覧も直すこと。
・字はすべて架空のもの。クリップボード・設定・構文ファイルは、この道具の中と一時フォルダだけで済ませ、この PC のものに触らない。
"""
import hashlib
import importlib
import io
import os
import pkgutil
import random
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 11
SHEETS, SHEET_STEPS = 700, 6        # 表のデータ：シートの数と、1つのシートへの操作の数
BOOKS, BOOK_STEPS = 45, 45          # 画面：文書の数と、1つの文書への操作の数
TEXTS = ["架空", "**太字**", ":-: 中央", "--: :_: 右下", "->2 字下げ", "[IMAGE 1]", "字\n[IMAGE 2]{2行2列}", "[IMAGE 3]{1行3列}後",
         "*点*と==印==", "[割付]{5}", "〔人名Ａ〕です", "長い説明の字が続く長い説明", "10", "9", ""]
PASTES = ["甲\t乙\r\n丙\t丁\r\n", "架空一郎\r\n", '"a\nb"\tc\r\n', "x\r\n" * 4]


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else repr(value).encode()).hexdigest()[:12]


def sheet_form(s):
    return (s.col_widths, s.row_heights, sorted(s.cells.items()), sorted(s.hlines.items()), sorted(s.vlines.items()),
            s.connectors, sorted(s.diagonals), sorted(s.wrap), s.title_rows, s.title_cols, s.images, s.used_size(),
            sorted(s.hidden), s.header, s.title, s.footer, s.filters)


class Recorder:
    """1つのソース（src）に操作をさせ、その都度の形を log に書く。"""

    def __init__(self, src, work, raw):
        sys.path.insert(0, str(src))
        import va_table
        assert Path(va_table.__file__).resolve().is_relative_to(Path(src).resolve()), va_table.__file__
        self.work, self.raw, self.log, self.rnd, self.shown = work, raw, [], random.Random(SEED), []
        self.m = {m.name: importlib.import_module(f"va_table.{m.name}") for m in pkgutil.iter_modules(va_table.__path__)
                  if m.name != "__main__"}

    def name(self, name):
        """名前を、どのモジュールにあっても取り出す（リファクタリングで移したものも、同じ名前で使うため）。"""
        return next(getattr(m, name) for m in self.m.values() if hasattr(m, name))

    def box(self, rows, cols):
        r, c = self.rnd.randrange(rows), self.rnd.randrange(cols)
        return r, c, min(r + self.rnd.randrange(3), rows - 1), min(c + self.rnd.randrange(3), cols - 1)

    def fill(self, s):
        R = self.rnd
        down, up = self.name("DIAG_DOWN"), self.name("DIAG_UP")
        for _ in range(14):
            s.set_text(R.randrange(min(s.rows, 12)), R.randrange(min(s.cols, 9)), R.choice(TEXTS))
        for _ in range(5):
            self.draw_border(s, 10, 8)
        s.toggle_diagonals([self.box(10, 8)], R.choice([(down,), (up,), (down, up)]))
        for _ in range(4):
            a, b, way = self.box(10, 8), self.box(10, 8), R.choice([self.name("RIGHT"), self.name("DOWN")])
            if self.name("check_connector")(way, a, b) is None:
                s.connectors.append(self.name("Connector")(
                    *a[:2], *b[:2], way, R.random() < .5, R.random() < .5, R.choice(self.name("LINE_KINDS")), *a[2:], *b[2:],
                    R.random() < .3))
        s.wrap |= {(R.randrange(10), R.randrange(8)) for _ in range(4)}

    def draw_border(self, s, rows, cols):
        _, _, mode, kind, _ = self.rnd.choice([c for c in self.name("BORDER_COMMANDS") if c and not isinstance(c[2], tuple)])
        s.set_borders(*self.box(rows, cols), mode, kind)

    # ---------- 表のデータ ----------

    def sheets(self):
        R, Sheet = self.rnd, self.name("Sheet")
        for k in range(SHEETS):
            s, other = Sheet(col_widths=[R.choice([10., 20., 33.]) for _ in range(9)],
                             row_heights=[R.choice([6., 8., 14.]) for _ in range(12)]), Sheet(name="別")
            self.fill(s)
            s.title_rows, s.title_cols = R.choice([None, (0, 1), (2, 4)]), R.choice([None, (0, 0), (1, 3)])
            for _ in range(SHEET_STEPS):
                at, n = R.randrange(8), R.randrange(1, 4)
                op = R.choice(["insert_rows", "delete_rows", "insert_cols", "delete_cols", "move", "move_other", "put_image",
                               "remove_images", "borders", "diagonals"])
                result = None
                if op.startswith(("insert", "delete")):
                    size = s.rows if op.endswith("rows") else s.cols
                    result = getattr(s, op)(min(at, size - op.startswith("delete")), n)
                elif op.startswith("move"):
                    box, to = self.box(s.rows, s.cols), s if op == "move" else other
                    r, c = R.randrange(s.rows), R.randrange(s.cols)
                    to.insert_rows(to.rows, r + 3 - to.rows)
                    to.insert_cols(to.cols, c + 3 - to.cols)
                    result = s.move_range(box, to, r, c)
                elif op == "put_image":
                    s.put_image(self.box(s.rows, s.cols), n)
                elif op == "remove_images":
                    result = s.remove_images([self.box(s.rows, s.cols)])
                elif op == "borders":
                    self.draw_border(s, s.rows, s.cols)
                else:
                    result = s.toggle_diagonals([self.box(s.rows, s.cols)], (R.choice(self.name("DIAG_DIRS")),))
                paths = [(s.connector_path(q), s.connector_cross(q)) for q in s.connectors]
                paths += [s.diagonal_path(d) for d in s.diagonals]
                self.log.append(f"sheet {k} {op} {result} {digest((sheet_form(s), sheet_form(other), paths))}")

    # ---------- 画面 ----------

    def open_window(self):
        """画面を作る。知らせの画面・文を入れる画面・クリップボードは、この道具の中のものに差し替える。"""
        config = self.m["config"]
        (self.work / "vatb").mkdir()
        self.app = app = self.name("MainWindow")(cfg=config.AppConfig(vatb_folder=str(self.work / "vatb")))
        tool = self

        class Box:
            def __getattr__(self, kind):
                return lambda title, text="", **kw: (tool.shown.append((kind, text)), True)[1]
        for name, m in self.m.items():
            if hasattr(m, "messagebox"):
                m.messagebox = Box()
            for dialog in ("NameDialog", "AreaDialog", "FilterDialog"):
                if hasattr(m, dialog) and name != "dialogs":
                    setattr(m, dialog, lambda *a, dialog=dialog, **kw: self.answer(dialog, a))
        self.clip = ""
        clipboard = self.m["clipboard"]
        clipboard.has_files, clipboard.text, clipboard.pictures = lambda: False, lambda w: self.clip or None, lambda: []
        app.clipboard_clear = lambda **kw: setattr(self, "clip", "")
        app.clipboard_append = lambda text, **kw: setattr(self, "clip", self.clip + text)
        app._focus_is_text = lambda: False
        app.show_marks = lambda: self.raw
        app.geometry("1500x900+0+0")
        app.update()

    def answer(self, dialog, args):
        R = self.rnd
        if dialog == "NameDialog":
            result = f"名{R.randrange(99)}"
        elif dialog == "AreaDialog":
            result = R.choice(["別紙", "**表**", ""]), R.choice(["", ":-: ", "--: "])
        else:
            result = R.choice([("asc", None), ("desc", None), ("clear", None), ("filter", list(args[2])[:2]), None])
        return type("Answer", (), {"result": result})()

    def picture(self, n):
        from PIL import Image
        b = io.BytesIO()
        Image.new("RGB", (40 * n, 30), (n * 40, 90, 60)).save(b, "PNG")
        return self.m["images"].from_bytes(b.getvalue())

    def canvas(self):
        b = self.app.grid.body
        return digest([(b.type(i), [round(v, 2) for v in b.coords(i)],
                        [(o, b.itemcget(i, o)) for o in ("fill", "text", "width", "dash", "tags") if o in b.itemconfigure(i)])
                       for i in b.find_all()])

    def new_book(self):
        R, app = self.rnd, self.app
        app.session.new()
        app._load_book()
        app.session.images.update({n: self.picture(n) for n in (1, 2, 3)})
        app.session.dictionary.register("架空一郎", "人名", "Ａ")
        s = app.current_sheet
        del s.row_heights[20:], s.col_widths[12:]
        self.fill(s)
        if R.random() < .4:             # 見出しの行があり、並べ替えとフィルタのできる表
            s.connectors.clear()
            s.diagonals.clear()
            s.title_rows = (0, 0)
            for r in range(6):
                for c in range(3):
                    s.set_text(r, c, str(R.randrange(40)))
        app.grid.redraw()

    def select(self):
        s = self.app.current_sheet
        self.app.grid.select_range(*self.box(s.rows, s.cols))

    def add_range(self):
        s, g = self.app.current_sheet, self.app.grid
        r1, c1, r2, c2 = self.box(s.rows, s.cols)
        g.sel.add((r1, c1), (r2, c2))
        g.redraw_selection()

    def in_editor(self, func):
        """セルの入力欄を出し、字を選んで（選ばないこともある）func を行う。"""
        R, g = self.rnd, self.app.grid
        g.begin_edit()
        ed = g.editor
        n = len(ed.get("1.0", "end-1c"))
        a, b = sorted((R.randrange(n + 1), R.randrange(n + 1)))
        ed.tag_remove("sel", "1.0", "end")
        if a != b and R.random() < .6:
            ed.tag_add("sel", f"1.0+{a}c", f"1.0+{b}c")
        func()
        if g.editor is not None:
            ed = g.editor
            self.log.append(f"editor {ed.get('1.0', 'end-1c')!r} {[str(i) for i in ed.tag_ranges('sel')]} {ed.index('insert')}")
            g.commit_edit() if R.random() < .7 else g.cancel_edit()

    def operations(self):
        app, g, R = self.app, self.app.grid, self.rnd
        axis = lambda: R.choice(["row", "col"])
        way = lambda: R.choice([self.name("RIGHT"), self.name("DOWN")])

        def size(axis):
            box = app.col_width_box if axis == "col" else app.row_height_box
            box.delete(0, "end")
            box.insert(0, R.choice(["12", "25.55", "x", "999"]))
            app.on_size_box(axis)

        def paste_text():
            self.clip = R.choice(PASTES)
            app.on_paste_cells()

        def filter_button():
            area = self.m["filtering"].area(app.current_sheet)
            if area:
                app.on_filter_button(R.choice(list(area.cols)))

        def text_wrap():
            app.wrap_var.set(R.random() < .5)
            app.on_text_wrap()

        def pen():
            app.on_highlight()
            app.on_pen_stroke()
            if g.pen:
                app.set_pen(False)
        formats = {
            "bold": lambda: app.on_wrap("**"), "dots": lambda: app.on_wrap("*"), "highlight": app.on_highlight,
            "distribute": app.on_distribute, "indent": app.on_indent,
            "align": lambda: app.on_align(R.choice([":-: ", "--: ", ":-- "])),
            "valign": lambda: app.on_align(R.choice([":|: ", ":_: ", ":^: "]), "valign")}
        return {
            **formats, **{f"editor_{k}": (lambda f=f: self.in_editor(f)) for k, f in formats.items()},
            "cut": lambda: app.on_copy_cells(cut=True),
            "move": lambda: (app.on_copy_cells(cut=True), self.select(), app.on_paste_cells()),
            "copy": app.on_copy_cells, "paste": app.on_paste_cells, "paste_text": paste_text,
            "fill_down": lambda: app.on_fill("row"), "fill_right": lambda: app.on_fill("col"),
            "delete": app.on_delete, "undo": app.on_undo, "redo": app.on_redo,
            "insert": lambda: app.on_insert(axis()), "delete_lines": lambda: app.on_delete_lines(axis()),
            "border": lambda: app.on_border(R.choice([c[0] for c in self.name("BORDER_COMMANDS") if c])),
            "connect": lambda: (self.select(), self.add_range(), app.on_connect(way())),
            "picture": lambda: app.put_picture(self.picture(2)), "delete_pictures": app.on_delete_images,
            "size": lambda: size(axis()), "autofit": lambda: app.on_autofit(axis(), [0, 1, 3]),
            "title": app.on_title, "area": lambda: app.on_area(R.choice(["header", "footer"])),
            "title_lines": lambda: app.on_title_lines(axis()), "filter": filter_button, "text_wrap": text_wrap,
            "add_sheet": app.on_add_sheet, "rename_sheet": app.on_rename_sheet, "delete_sheet": app.on_delete_sheet,
            "move_sheet": lambda: app.on_move_sheet(R.choice([-1, 1])), "show_sheet": lambda: app.show_sheet(R.randrange(3)),
            "replace": lambda: app.replace_all(R.choice(["架空", "字", "ない"]), R.choice(["仮", "架空一郎"])),
            "pen": pen, "two_ranges": lambda: (self.select(), self.add_range())}

    def books(self):
        app, g, R = self.app, self.app.grid, self.rnd
        operations = self.operations()
        for k in range(BOOKS):
            self.new_book()
            for step in range(BOOK_STEPS):
                name = R.choice(list(operations))
                if name != "paste" and R.random() < .8:
                    self.select()
                    if R.random() < .15:
                        self.add_range()
                self.shown.clear()
                app.status.configure(text="")
                error = ""
                try:
                    operations[name]()
                except Exception as e:
                    error = f"{type(e).__name__}: {e}"
                self.log.append(
                    f"book {k}.{step} {name} {error} {app.status.cget('text')!r} {self.shown} "
                    f"{digest([sheet_form(s) for s in app.session.book.sheets])} {g.sel.ranges()} {g.cursor} {app.sheet_index} "
                    f"{len(app._undo)},{len(app._redo)} {app.align_var.get()!r} {app.valign_var.get()!r} "
                    f"{app.cell_info.cget('text')!r} {self.canvas()} {digest(self.clip)}")
            self.log.append("vatb " + digest(self.m["vatb"].body_text(app.session.book)))
            if k % 3 == 0:
                self.log.append("pdf " + self.pdf(app.session.preview_pdf()))

    def pdf(self, source):
        import pypdfium2
        doc = pypdfium2.PdfDocument(source)
        try:
            return " ".join(digest(p.render(scale=1).to_pil().tobytes()) + digest(p.get_textpage().get_text_bounded()) for p in doc)
        finally:
            doc.close()

    # ---------- サンプル（写し） ----------

    def samples(self, folder):
        s, vatb = self.app.session, self.m["vatb"]
        for source in sorted(folder.iterdir()):
            if source.suffix == ".vatb":        # PDF と一緒に開く
                continue
            work = Path(tempfile.mkdtemp(dir=self.work))
            shutil.copytree(folder, work / "写し")
            path = work / "写し" / source.name
            s.cfg.vatb_folder = str(work / "写し")
            s.new()
            if source.suffix == ".pdf":
                s.open_vatb(work / "写し" / ("SAMPLE45.vatb" if "複数ページ" in source.name else "SAMPLE23.vatb"), path)
            else:
                (s.open_excel if source.suffix in (".xlsx", ".xlsm") else s.open_table)(path)
            self.app._load_book()
            self.app.update()
            text = vatb.body_text(s.book)
            s.save(work / "保存.pdf")
            self.log.append(f"sample {source.name} {digest(text)} {self.canvas()} {self.pdf(work / '保存.pdf')}")
            s.open_vatb(s.vatb_path, work / "保存.pdf")
            self.log.append(f"reopened {source.name} {vatb.body_text(s.book) == text} {len(s.dictionary.entries)}")


def record(src, out, raw):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ["VA_TABLE_CONFIG_DIR"] = str(Path(folder) / "設定")
        tool = Recorder(src, Path(folder), raw)
        tool.sheets()
        tool.open_window()
        tool.books()
        if (ROOT / "サンプル").is_dir():
            tool.samples(ROOT / "サンプル")
        tool.app.destroy()
    Path(out).write_text("\n".join(line.replace("\n", "⏎") for line in tool.log), encoding="utf-8")


def main():
    if sys.argv[1:2] == ["--record"]:
        record(sys.argv[2], sys.argv[3], sys.argv[4] == "raw")
        return 0
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    failed = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        folder = Path(folder)
        archive = subprocess.run(["git", "archive", sys.argv[1], "src", "assets"], cwd=ROOT, check=True, capture_output=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(folder / "before", filter="data")
        for mode, label in (("formatted", "書式付き"), ("raw", "構文")):
            logs = []
            for name, src in (("before", folder / "before" / "src"), ("after", ROOT / "src")):
                out = folder / f"{name}_{mode}.txt"
                subprocess.run([sys.executable, __file__, "--record", str(src), str(out), mode], check=True)
                logs.append(out.read_text(encoding="utf-8").split("\n"))
            different = [(a, b) for a, b in zip(*logs) if a != b]
            count = len(different) + abs(len(logs[0]) - len(logs[1]))
            errors = sum("Error: " in line for line in logs[1])
            print(f"［{label}］ {len(logs[1])} 行のうち、食い違い {count} 行（操作の中の誤り {errors} 件）")
            for a, b in different[:5]:
                print(f"  前：{a[:400]}\n  後：{b[:400]}")
            failed = failed or bool(count)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
