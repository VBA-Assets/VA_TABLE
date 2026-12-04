"""ヘルプ・エラーの知らせ・診断情報（app.MainWindow の部品。mixin）。"""
from pathlib import Path
from tkinter import messagebox

from . import ABOUT_LINE, APP_NAME, VERSION_LABEL, diagnostics, errors, vatb
from .book import DEFAULT_FONT_SIZE
from .doctypes import DOC_TYPES, ORIENTATION_LABELS, PAGE_NUMBER_LABELS
from .fields import format_number


class HelpMixin:
    # ======================================================================
    # エラー・ヘルプ（標準 02「メッセージとエラー」「診断情報」）
    # ======================================================================

    def show_error(self, message, exc, stage):
        self.errors.record(exc, stage)
        messagebox.showwarning(APP_NAME, f"{message}\n{errors.describe(exc)}", parent=self)

    def report_callback_exception(self, exc_type, exc, tb):
        self.errors.record(exc, "画面の処理")
        super().report_callback_exception(exc_type, exc, tb)

    def about_text(self):
        return f"{APP_NAME}  {VERSION_LABEL}\n{ABOUT_LINE}\n\nVBAアセット（vba-assets.net）\nMIT License"

    def on_about(self):
        messagebox.showinfo(APP_NAME, self.about_text(), parent=self)

    def diagnostic_text(self):
        """診断情報の文。中身（表の字・仮名化した語と記号・シートの名前・ファイルの名前と場所）を一切入れない。"""
        cfg, s = self.cfg, self.session
        yes = lambda flag: "はい" if flag else "いいえ"
        settings = [
            f"新しい文書の既定：{DOC_TYPES[cfg.doc_type].label}・ページ番号 {PAGE_NUMBER_LABELS[cfg.page_number]}・"
            f"向き {ORIENTATION_LABELS[cfg.orientation]}",
            f"構文ファイルの保存場所：{'既定の場所' if Path(cfg.vatb_folder) == vatb.default_folder() else '変えた場所'}",
            f"PDF を保存したフォルダ（覚えている数）：{len(cfg.pdf_folders)}",
            f"AI への指示：{'書き換えあり' if cfg.ai_prompt else '既定'}",
            f"シートの一覧・仮名リスト：書体 {cfg.list_font_family or '既定'}・{cfg.list_font_size}pt・"
            f"行の間隔 {cfg.list_line_spacing_pt}pt",
            f"テーブルの倍率：{cfg.table_zoom}%・マークダウン {yes(cfg.show_marks)}",
            f"ウィンドウ：{cfg.window_geometry or '設定なし'}・最大化 {yes(cfg.window_zoomed)}・"
            f"プレビュー {yes(cfg.preview_visible)}・シート {yes(cfg.sheets_visible)}・AI 連携 {yes(cfg.ai_visible)}"]
        book = s.book
        cells = sum(len(x.cells) for x in book.sheets)
        lines_ = sum(len(x.hlines) + len(x.vlines) for x in book.sheets)
        connectors = sum(len(x.connectors) for x in book.sheets)
        diagonals = sum(len(x.diagonals) for x in book.sheets)
        kinds = {}
        for e in s.dictionary.entries.values():
            kinds[e.kind] = kinds.get(e.kind, 0) + 1
        state = [
            f"文書の種類：{DOC_TYPES[s.settings.doc_type].label}・ページ番号 {PAGE_NUMBER_LABELS[s.settings.page_number]}・"
            f"向き {ORIENTATION_LABELS[s.settings.orientation]}",
            f"保存：{f'版 {s.version}' if s.version else 'まだ'}・保存していない変更 {yes(s.is_modified())}",
            f"シート {len(book.sheets)}・字のあるセル {cells}・罫線の辺 {lines_}・線 {connectors}・斜線 {diagonals}・字の大きさ "
            + "・".join(sorted({format_number(x.font_size) for x in book.sheets}, key=float))
            + ("pt" if all(x.font_size == DEFAULT_FONT_SIZE for x in book.sheets) else "pt（既定から変えたシートあり）"),
            "仮名化した語：" + (f"{len(s.dictionary.entries)} 語（" + "・".join(f"{k} {n}" for k, n in sorted(kinds.items()))
                              + "）" if s.dictionary.entries else "なし")]
        return diagnostics.diagnostic_text(self, APP_NAME, VERSION_LABEL, settings, state, self.errors)

    def on_copy_diagnostics(self):
        self.clipboard_clear()
        self.clipboard_append(self.diagnostic_text())
        messagebox.showinfo(APP_NAME, "診断情報をコピーしました。\n\n不具合を相談するときは、これを貼り付けて渡してください。"
                                      "版・環境・設定・件数・誤りの起きた場所だけが入っていて、表の中身、仮名化した語、"
                                      "シートやファイルの名前、ファイルやフォルダの場所は入っていません。\n"
                                      "渡す前に、メモ帳などに貼り付けて、中身を確かめることができます。", parent=self)
