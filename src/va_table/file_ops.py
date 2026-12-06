"""ファイルの操作（開く・保存・閉じる・印刷）。メインの画面（app.MainWindow）の部品（mixin）。

・保存は、PDF（実名）と構文ファイル（記号。決まったフォルダの <文書ID>.vatb）を、いつも同じ版で書く（VA Document と同じ）。
  初めての保存だけ PDF の場所を尋ね、2回目からは同じファイルに上書きする（標準 02「メニュー」）。
・開くのは、VA Table の PDF か構文ファイル。PDF と構文ファイルを突き合わせて、仮名化した語の一覧を作り直す。
  CSV・TSV・Excel（.xlsx・.xlsm）も開ける（新しい文書として開く。tablefile.py・excelfile.py。2026-11-29 班長指示）。
・選んだファイルの場所は、PDF を保存したフォルダの一覧（構文ファイルから PDF を探すため）のほかは覚えない。
・エクスプローラーから落としたファイル（2026-12-06 班長決定。VA Document と同じ tkinterdnd2）：画像のファイルなら図として
  入れ、ほかのファイルなら［開く］と同じく開く。
"""
import re
from pathlib import Path
from tkinter import filedialog, messagebox

from . import APP_NAME, config, errors, images, printing, tablefile, vatb
from .dialogs import ChangedOutsideDialog, MissingDialog, PrintDialog
from .pseudonym import tokens_in
from .recover import PdfMismatch


# 落としたときに図として入れるファイルの拡張子（［図］のファイルを選ぶ画面の「画像」と同じ）
IMAGE_SUFFIXES = tuple(p[1:] for p in images.FILE_TYPES[0][1].split())
# 落としたファイルの一覧（tkdnd の文字列。空白を含むパスは {} で囲まれる）
_DROP_PATH_RE = re.compile(r"\{([^}]*)\}|(\S+)")


def dropped_paths(data):
    """落としたファイルのパスの一覧。Tcl の splitlist はバックスラッシュを解釈して Windows のパスを壊すので、
    {} と空白だけで分ける（VA Document の dropped_paths と同じ）。"""
    return [braced or bare for braced, bare in _DROP_PATH_RE.findall(data)]


class FileMixin:

    # ---------- 落とす（エクスプローラーからのドラッグアンドドロップ。2026-12-06 班長決定） ----------

    def _init_file_drop(self, widgets):
        """エクスプローラーからファイルを落とせるようにする（VA Document と同じ tkinterdnd2）。widgets は落とす先（ウィンドウの中の
        枠・テーブル・プレビュー・シートの一覧。ウィンドウ〔tk.Tk〕そのものは、tkinterdnd2 の <<Drop>> を結び付けられない）。
        tkinterdnd2 がない・読めないとき（ソースから使う Mac など）は、落とせないだけで、ほかは変わらない。できたら True。"""
        try:
            from tkinterdnd2 import DND_FILES, TkinterDnD
            TkinterDnD._require(self)
            for w in widgets:
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self._on_file_drop)
        except Exception:
            return False
        return True

    def _on_file_drop(self, event):
        # 落とす操作が終わってから入れる・開く（落としている間に画面を出すと、エクスプローラーが待たされる）
        paths, widget, x, y = dropped_paths(event.data), event.widget, event.x_root, event.y_root
        self.after(0, lambda: self.on_dropped(paths, widget, x, y))
        return event.action

    def on_dropped(self, paths, widget=None, x_root=0, y_root=0):
        """落としたファイル。画像のファイルがあれば、最初の1つを図として入れる（テーブルに落としたら落とした所に、ほかの所に
        落としたら選んでいる範囲に。image_ops.drop_picture）。画像がなければ、［開く］と同じく開く（1つだけ。開けない種類は open_path が
        知らせる）。"""
        pictures = [Path(p) for p in paths if Path(p).suffix.lower() in IMAGE_SUFFIXES and Path(p).is_file()]
        if pictures:
            self.drop_picture(pictures[0], widget is self.grid.body, x_root, y_root)
            return
        if len(paths) != 1:
            messagebox.showinfo(APP_NAME, "開くファイルを1つだけ落としてください。", parent=self)
            return
        path = Path(paths[0])
        if path.is_dir():
            messagebox.showinfo(APP_NAME, f"フォルダは開けません：{path.name}", parent=self)
            return
        self.open_path(path)

    # ---------- 開く ----------

    def on_open(self):
        self.grid.commit_edit()
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(parent=self, title="開く",
                                          filetypes=[("開けるファイル", f"*.pdf *{vatb.EXTENSION} *.xlsx *.xlsm *.csv *.tsv"),
                                                     ("PDF", "*.pdf"), ("構文ファイル", f"*{vatb.EXTENSION}"),
                                                     ("Excel", "*.xlsx *.xlsm"), ("CSV・TSV", "*.csv *.tsv")])
        if path:
            self.open_path(Path(path), confirmed=True)

    def open_path(self, path, confirmed=False):
        """ファイルを開く。開けたら True。"""
        if not confirmed and not self._confirm_discard():
            return False
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            try:
                if path.suffix.lower() == ".pdf":
                    result = self._open_pdf(path)
                elif path.suffix.lower() == vatb.EXTENSION:
                    result = self._open_vatb(path)
                elif path.suffix.lower() in tablefile.EXTENSIONS:
                    result = self.session.open_table(path)
                elif path.suffix.lower() in tablefile.EXCEL_EXTENSIONS:
                    result = self.session.open_excel(path)
                elif path.suffix.lower() == tablefile.OLD_EXCEL_EXTENSION:
                    messagebox.showinfo(APP_NAME, "古い形式の Excel のファイル（.xls）は開けません。Excel で開き、"
                                        "［名前を付けて保存］で .xlsx の形式にしてから開いてください。", parent=self)
                    return False
                else:
                    messagebox.showinfo(APP_NAME, "VA Table で開けるのは、VA Table の PDF・構文ファイル（.vatb）と、Excel（.xlsx・.xlsm）・CSV・TSV です。",
                                        parent=self)
                    return False
            except vatb.NoSeparator as e:
                self.errors.record(e, "開く")
                messagebox.showerror(APP_NAME, f"構文ファイルとして読めません。\n{e}", parent=self)
                return False
            except (PdfMismatch, OSError, ValueError) as e:
                self.errors.record(e, "開く")
                messagebox.showerror(APP_NAME, f"開けませんでした。\n{errors.describe(e)}", parent=self)
                return False
        finally:
            self.config(cursor="")
        if result is None:
            return False
        if result.unresolved:
            dlg = MissingDialog(self, self.session, result)
            self.session.resolve(dlg.answers)
            self.session.pseudonymize_book()
        self._load_book()
        if result.messages:
            messagebox.showinfo(APP_NAME, "\n\n".join(result.messages), parent=self)
        self.status.configure(text=f"{path.name} を開きました{result.note or '。'}")
        return True

    def _open_vatb(self, path):
        try:
            return self.session.open_vatb(path)
        except FileNotFoundError:
            pass
        answer = messagebox.askyesnocancel(
            APP_NAME, "この構文ファイルの PDF が、これまでに保存したフォルダに見つかりません。\n"
                      "PDF を選びますか？（［いいえ］なら、PDF なしで開き、記号の元の語を尋ねます）", parent=self)
        if answer is None:
            return None
        if answer:
            pdf = filedialog.askopenfilename(parent=self, title="PDF を選ぶ", filetypes=[("PDF", "*.pdf")])
            if not pdf:
                return None
            return self.session.open_vatb(path, Path(pdf))
        return self.session.open_vatb(path, False)

    def _open_pdf(self, path):
        try:
            return self.session.open_pdf(path)
        except FileNotFoundError:
            pass
        if not messagebox.askyesno(APP_NAME, "この PDF の構文ファイルが、構文ファイルのフォルダに見つかりません。"
                                   "構文ファイルを選びますか？", parent=self):
            return None
        other = filedialog.askopenfilename(parent=self, title="構文ファイルを選ぶ",
                                           filetypes=[("構文ファイル", f"*{vatb.EXTENSION}")])
        if not other:
            return None
        return self.session.open_vatb(Path(other), path)

    # ---------- 保存 ----------

    def on_save(self, check_outside=True, allow_unknown=False):
        """PDF と構文ファイルを保存する。保存できたら True。"""
        self.grid.commit_edit()
        s = self.session
        if check_outside and s.version and s.vatb_changed_outside():
            choice = ChangedOutsideDialog(self, at_save=True).result
            if choice is None:
                return False
            if choice == "import":
                return self._import_outside()
        released = s.released_in()
        if released:
            words = "、".join(f"「{w}」（{n} か所）" for w, n in list(released.items())[:10])
            if not messagebox.askyesno(APP_NAME, f"仮名化を解除した語・変える前の元の語が、構文ファイルに実名のまま残ります：\n{words}\n\n"
                                       "AI に渡す前に、仮名化し直すか、消してください。このまま保存しますか？", parent=self):
                return False
            s.accept_released(released)
        if not allow_unknown:
            unknown = [t for t in dict.fromkeys(tokens_in(s.body())) if s.dictionary.find(t) is None]
            if unknown and not messagebox.askyesno(
                    APP_NAME, "元の語が分からない記号があります（PDF にも記号のまま出ます）：\n" + "、".join(unknown[:10])
                    + "\n\nこのまま保存しますか？", parent=self):
                return False
            missing = s.missing_images()
            if missing and not messagebox.askyesno(
                    APP_NAME, "データのない図があります（PDF なしで開いたときなど。PDF には何も出ません）：図 "
                    + "・".join(map(str, missing[:10])) + "\n\nこのまま保存しますか？", parent=self):
                return False
        path = s.pdf_path
        if path is None:
            initial = Path(self.cfg.pdf_folders[0]) if self.cfg.pdf_folders else Path.home()
            name = filedialog.asksaveasfilename(parent=self, title="保存（PDF の場所と名前）", defaultextension=".pdf",
                                                initialdir=str(initial) if initial.is_dir() else None,
                                                filetypes=[("PDF", "*.pdf")])
            if not name:
                return False
            path = Path(name)
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            s.save(path)
        except (OSError, ValueError) as e:
            self.show_error("保存できませんでした。", e, "保存")
            return False
        finally:
            self.config(cursor="")
        config.save(self.cfg)
        self._update_title()
        self.status.configure(text=f"版 {s.version} を保存しました（{path.name} と、構文ファイル）。")
        return True

    def _confirm_discard(self):
        """保存していない変更があれば、保存するかを尋ねる。続けてよければ True。"""
        self.grid.commit_edit()
        if not self.session.is_modified():
            return True
        answer = messagebox.askyesnocancel(APP_NAME, "保存していない変更があります。保存しますか？", parent=self)
        if answer is None:
            return False
        return self.on_save() if answer else True

    # ---------- 閉じる ----------

    def on_close_document(self):
        """［閉じる］：今の文書を閉じて、白紙の文書にする（VA Table は終わらない。標準 02「メニュー」）。"""
        if self.is_blank():
            return
        if not self._confirm_discard():
            return
        self.session.new()
        self._load_book()
        self.status.configure(text="文書を閉じました。")

    # ---------- 印刷 ----------

    def on_print(self):
        self.grid.commit_edit()
        if not printing.available() or self.is_blank():
            return
        data = self.session.preview_pdf(highlight=False)
        try:
            names = printing.printers()
            chosen = self._last_printer or printing.default_printer()
        except Exception as e:
            self.show_error("プリンターの一覧を読めませんでした。", e, "印刷")
            return
        if not names:
            messagebox.showinfo(APP_NAME, "使えるプリンターがありません。", parent=self)
            return
        result = PrintDialog(self, data, names, chosen, printing.show_properties).result
        if result is None:
            return
        name, mode, copies, pages = result
        self._last_printer = name
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            hdc = printing.make_dc(name, mode, copies, landscape=self.session.settings.orientation == "Landscape")
            doc_name = self.session.pdf_path.name if self.session.pdf_path else APP_NAME
            n = printing.print_pdf(data, hdc, doc_name, pages)
        except Exception as e:
            self.show_error("印刷できませんでした。", e, "印刷")
            return
        finally:
            self.config(cursor="")
        self.status.configure(text=f"{n} ページを印刷しました。")
