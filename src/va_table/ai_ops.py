"""AI 連携：仮名化（選択範囲を仮名化・解除・一覧）、構文ファイルのコピー、AI の回答の取り込み、外で書き換えられた構文ファイルの
取り込み、仮名化する語の読み込み、「AI 連携」の欄を出す・隠す。VA Document の ai_ops.py を、表に合わせて直したもの。

メインの画面（app.MainWindow）の部品（mixin）。
"""
from tkinter import TclError, filedialog, messagebox

from . import APP_NAME, clipboard, config, errors, marks, vatb
from .book import address
from .dialogs import (UNREGISTER, ChangedOutsideDialog, EditDialog, LoadEntriesDialog, RegisterDialog,
                      RegisterManyDialog)
from .pseudonym import KINDS, TOKEN_RE, NotRegistrable, tokens_in, trim_selection
from .recover import PdfMismatch


class AiMixin:

    def _refresh_dictionary(self):
        self.tree.delete(*self.tree.get_children())
        for e in sorted(self.session.dictionary.entries.values(), key=lambda e: (KINDS.index(e.kind), e.token)):
            self.tree.insert("", "end", iid=e.token, values=(e.token, e.word, e.kind))
        self._sync_ai_area()

    # ---------- 「AI 連携」を出す・隠す（VA Document と同じ） ----------

    def ai_shown(self):
        return bool(self._dictionary_frame.winfo_manager())

    def on_toggle_ai(self):
        self.cfg.ai_visible = bool(self.ai_var.get())
        self._ai_forced = False
        config.save(self.cfg)
        self._sync_ai_area()

    def _sync_ai_area(self):
        """仮名リスト・「AI 連携」の組を、出す・隠す。仮名化する語がある文書では、チェックに関わらず出し、外せなくする。"""
        own = self.__dict__
        if "_dictionary_frame" not in own or "ai_check" not in own:
            return
        has_words = bool(self.session.dictionary.entries)
        if has_words:
            self._ai_forced = True
        show = self.cfg.ai_visible or own.get("_ai_forced", False)
        self.ai_var.set(show)
        self.ai_check.configure(state="disabled" if has_words else "normal")
        if show == self.ai_shown():
            return
        if show:
            self._dictionary_frame.pack(side="bottom", fill="x", before=self._grid_frame)
            self._ai_box.pack(before=self.ribbon, **self.AI_BOX_PACK)
        else:
            self._dictionary_frame.pack_forget()
            self._ai_box.pack_forget()
        self.after_idle(self._align_ribbon_heights)

    # ---------- 仮名化 ----------

    def _selected_word(self):
        """仮名化する語：セルの入力欄で字を選んでいれば、その字。そうでなければ、今のセルの字（記号を除いたもの）。"""
        ed = self.grid.editor
        if ed is not None:
            try:
                return ed.get("sel.first", "sel.last")
            except TclError:
                return marks.plain(self.grid.editor_text())
        return marks.plain(self.current_sheet.text(*self.grid.cursor))

    def on_register(self):
        """［選択範囲を仮名化…］。選んだセル（字のあるもの）のすべてが仮名化されていれば、解除する。そうでなく複数のセルを
        選んでいれば、選んだセルの字のすべてを仮名化する（どちらも 2026-11-29 班長指示）。"""
        g = self.grid
        if g.editor is None:
            tokens = self._cell_tokens()
            if tokens:
                self._unregister_cells(tokens)
                return
            if len(g.selected_cells()) > 1:
                self._register_cells()
                return
        word = trim_selection(self._selected_word())
        if not word:
            messagebox.showinfo(APP_NAME, "仮名化する語のセルを選ぶか、セルの入力欄で語を選んでから押してください。", parent=self)
            return
        d = self.session.dictionary
        found = d.find(word)
        if found is not None:
            if messagebox.askyesno(APP_NAME, f"「{found.word}」は {found.token} として仮名化しています。仮名化を解除しますか？",
                                   parent=self):
                self._unregister(found.token)
            return
        try:
            d.check(word)
        except NotRegistrable as e:
            messagebox.showerror(APP_NAME, str(e), parent=self)
            return
        chosen = RegisterDialog(self, word, d).result
        if chosen is None:
            return
        editing = self.grid.editor is not None
        text = self.grid.editor_text() if editing else None
        cell = self.grid.cursor
        if editing:
            self.grid.cancel_edit()
        self.begin_change()
        if editing:
            self.current_sheet.set_text(*cell, text)
        token = d.register(word, *chosen)
        self.session.pseudonymize_book()        # 表の同じ語を、すべて記号に置き換える
        self._refresh_dictionary()
        self.changed(f"「{word}」を {token} として仮名化しました。")

    def _cell_words(self):
        """選んだセルの字（記号を除いたもの）のうち、仮名化する語（同じ字は1つ）と、仮名化しないセルの理由ごとの番地。"""
        s, d = self.current_sheet, self.session.dictionary
        words, skipped = {}, {}
        for r, c in sorted(self.grid.selected_cells()):
            word = trim_selection(marks.plain(s.text(r, c)))
            if not word or word in d.entries or TOKEN_RE.fullmatch(word):
                continue                    # 空のセル・仮名化しているセル
            if "\n" in word:
                skipped.setdefault("改行のあるセル", []).append(address(r, c))
                continue
            if TOKEN_RE.search(word):
                skipped.setdefault("記号の混じったセル", []).append(address(r, c))
                continue
            try:
                d.check(word)
            except NotRegistrable:
                skipped.setdefault("仮名化できない字のセル", []).append(address(r, c))
                continue
            words[word] = None
        return list(words), skipped

    def _register_cells(self):
        """選んだ複数のセルの字を、まとめて仮名化する。字が1種類なら記号は1つ、2種類以上なら、記号の字の後ろに乱数の枝番を
        付ける（仮名どうしの関連を推し量られないように）。"""
        words, skipped = self._cell_words()
        note = "".join(f"\n{why}は、仮名化していません（{'・'.join(cells[:8])}"
                       f"{f' ほか {len(cells) - 8} セル' if len(cells) > 8 else ''}）。セルの中の語を選んで仮名化してください。"
                       for why, cells in skipped.items())
        if not words:
            messagebox.showinfo(APP_NAME, "選んだセルに、仮名化する字がありません。" + note, parent=self)
            return
        d = self.session.dictionary
        if len(words) == 1:
            chosen = RegisterDialog(self, words[0], d).result
        else:
            chosen = RegisterManyDialog(self, words, d).result
        if chosen is None:
            return
        self.begin_change()
        if len(words) == 1:
            message = f"「{words[0]}」を {d.register(words[0], *chosen)} として仮名化しました。"
        else:
            d.register_branched(words, *chosen)
            message = f"{len(words)} 種類の字を、乱数の枝番を付けた記号で仮名化しました。"
        self.session.pseudonymize_book()        # 表の同じ語を、すべて記号に置き換える
        self._refresh_dictionary()
        self.changed(message)
        if note:
            messagebox.showinfo(APP_NAME, message + note, parent=self)

    def _selected_texts(self):
        """選んだ範囲の、字のあるセルの字（番地の順。絞り込みで隠れた行は除く。右クリックのたびに使う）。"""
        s = self.current_sheet
        return [s.cells[key] for key in self.grid.sel.filled_cells(s)]

    def selected_tokens(self):
        """選んだ範囲のセルにある記号の並び（同じものは1つ）。"""
        return list(dict.fromkeys(t for text in self._selected_texts() for t in tokens_in(text)))

    def _cell_tokens(self):
        """選んだセル（字のあるもの）のすべてに記号があれば、その記号の並び（同じものは1つ）。記号のないセルがあるか、字の
        あるセルがなければ None。"""
        texts = self._selected_texts()
        if not texts or not all(tokens_in(text) for text in texts):
            return None
        return self.selected_tokens()

    def on_unregister_cells(self):
        """右クリックの［選択範囲の仮名化を解除…］。記号のないセルが混じっていても、選んだ範囲の記号を解除する。"""
        self.grid.commit_edit()
        tokens = self.selected_tokens()
        if not tokens:
            messagebox.showinfo(APP_NAME, "選んだ範囲に、仮名化した語がありません。", parent=self)
            return
        self._unregister_cells(tokens)

    def _unregister_cells(self, tokens):
        """選んだ範囲の記号の仮名化を、まとめて解除する（確かめてから）。解除は、選んだセルだけでなく、表の同じ記号のすべてに
        効く（一部だけ実名に戻すと、戻した実名が構文ファイルに残り、AI に渡るため）。"""
        d = self.session.dictionary
        entries = [e for e in map(d.find, tokens) if e is not None]
        if not entries:
            messagebox.showinfo(APP_NAME, "選んだセルの記号は、元の語が分からないため、解除できません。", parent=self)
            return
        if len(entries) == 1:
            question = f"「{entries[0].word}」は {entries[0].token} として仮名化しています。仮名化を解除しますか？"
        else:
            listed = "\n".join(f"{e.token}　{e.word}" for e in entries[:12])
            more = f"\nほか {len(entries) - 12} 個" if len(entries) > 12 else ""
            question = f"次の {len(entries)} 個の仮名化を解除しますか？\n\n{listed}{more}"
        question += "\n\n表・表題・ヘッダー・フッターの同じ記号は、すべて元の語に戻ります（Ctrl+Z で元に戻せます）。"
        if not messagebox.askyesno(APP_NAME, question, parent=self):
            return
        if len(entries) == 1:
            self._unregister(entries[0].token)
            return
        self.begin_change()
        for e in entries:
            self.session.unregister(e.token)        # 表の記号を、元の語に戻す
        self._refresh_dictionary()
        self.changed(f"{len(entries)} 個の仮名化を解除しました。")

    def register_in_dialog(self, dialog, selected, text):
        """表題・ヘッダー・フッターの画面で選んだ語を仮名化し、仮名化した後の欄の字を返す（しなければ None）。"""
        word = trim_selection(selected)
        if not word:
            messagebox.showinfo(APP_NAME, "仮名化する語を、欄の中で選んでから押してください。", parent=dialog)
            return None
        d = self.session.dictionary
        if d.find(word) is None:
            try:
                d.check(word)
            except NotRegistrable as e:
                messagebox.showerror(APP_NAME, str(e), parent=dialog)
                return None
            chosen = RegisterDialog(dialog, word, d).result
            if chosen is None:
                return None
            self.begin_change()
            token = d.register(word, *chosen)
            self.session.pseudonymize_book()    # 表・表題・ヘッダー・フッターの同じ語を、すべて記号に置き換える
            self._refresh_dictionary()
            self.changed(f"「{word}」を {token} として仮名化しました。")
        return d.pseudonymize(text)

    def _unregister(self, token):
        self.grid.commit_edit()
        self.begin_change()
        e = self.session.unregister(token)      # 表の記号を、元の語に戻す
        self._refresh_dictionary()
        if e:
            self.changed(f"「{e.word}」（{e.token}）の仮名化を解除しました。")

    def on_edit_entry(self):
        sel = self.tree.selection()
        if not sel:
            return
        e = self.session.dictionary.find(sel[0])
        if e is None:
            return
        chosen = EditDialog(self, e, self.session.dictionary).result
        if chosen is None:
            return
        if chosen == UNREGISTER:
            self._unregister(e.token)
            return
        self.grid.commit_edit()
        self.begin_change()
        try:
            old_word, old_token = self.session.edit(e.token, *chosen)
        except NotRegistrable as err:
            self._undo.pop()
            messagebox.showerror(APP_NAME, str(err), parent=self)
            return
        self._refresh_dictionary()
        self.tree.selection_set(e.token)
        changes = []
        if old_token != e.token:
            changes.append(f"記号を {old_token} から {e.token} に")
        if old_word != e.word:
            changes.append(f"元の語を「{old_word}」から「{e.word}」に")
        self.changed(("、".join(changes) + "変えました。") if changes else "変えていません。")

    def on_load_entries(self):
        """［ファイルから読み込む］：同じ案件のほかの表の PDF か構文ファイルから、仮名化した語を今の一覧に足す（VA Document と同じ）。"""
        path = filedialog.askopenfilename(parent=self, title="仮名化する語を読み込むファイル",
                                          filetypes=[("PDF・構文ファイル", f"*.pdf *{vatb.EXTENSION}"),
                                                     ("PDF", "*.pdf"), ("構文ファイル", f"*{vatb.EXTENSION}")])
        if not path:
            return
        try:
            try:
                vatb_path, pdf_path = self.session.other_files(path)
            except FileNotFoundError as e:
                kind, found = e.args
                msg = ("この PDF の構文ファイルが、構文ファイルのフォルダに見つかりません。構文ファイルを選びますか？"
                       if kind == "vatb" else
                       "この構文ファイルの PDF が、これまでに保存したフォルダに見つかりません。PDF を選びますか？")
                if not messagebox.askyesno(APP_NAME, msg, parent=self):
                    return
                types = [("構文ファイル", f"*{vatb.EXTENSION}")] if kind == "vatb" else [("PDF", "*.pdf")]
                other = filedialog.askopenfilename(parent=self, title="ファイルを選ぶ", filetypes=types)
                if not other:
                    return
                vatb_path, pdf_path = (other, found) if kind == "vatb" else (found, other)
            loaded = self.session.entries_from(vatb_path, pdf_path)
        except vatb.NoSeparator as e:
            self.errors.record(e, "仮名化する語の読み込み")
            messagebox.showerror(APP_NAME, f"構文ファイルとして読めません。\n{e}", parent=self)
            return
        except (PdfMismatch, OSError, ValueError) as e:
            self.errors.record(e, "仮名化する語の読み込み")
            messagebox.showerror(APP_NAME, f"読み込めませんでした。\n{errors.describe(e)}", parent=self)
            return
        plan = loaded.plan
        if plan.conflicts:
            lines = "\n".join("　" + why for _, why in plan.conflicts[:10])
            more = f"\n　ほか {len(plan.conflicts) - 10} 語" if len(plan.conflicts) > 10 else ""
            messagebox.showwarning(APP_NAME, f"この表の仮名化する語と食い違うため、読み込みませんでした（{loaded.pdf_path.name}）：\n"
                                   f"{lines}{more}\n\n同じ案件のファイルなら、この表の一覧（ダブルクリックで編集）を直してから、"
                                   "もう一度読み込んでください。", parent=self)
            return
        if not plan.add:
            messagebox.showinfo(APP_NAME, f"新しく読み込む語はありません（{loaded.pdf_path.name}。同じ語 {len(plan.same)} 語）。",
                                parent=self)
            return
        if not LoadEntriesDialog(self, loaded).ok:
            return
        self.grid.commit_edit()
        self.begin_change()
        n = self.session.merge_entries(loaded)
        self.session.pseudonymize_book()
        self._refresh_dictionary()
        self.changed(f"{loaded.pdf_path.name} の表から、仮名化する語を {n} 語読み込みました。")

    # ---------- 構文ファイルのコピー・AI の回答の取り込み ----------

    def on_copy_vatb(self):
        """構文ファイルの中身をクリップボードに写す（直していれば、先に保存する）。"""
        self.grid.commit_edit()
        s = self.session
        saved = ""
        if s.is_modified() or s.version == 0 or not s.vatb_path.exists():
            if not messagebox.askyesno(APP_NAME, "構文ファイルをコピーする前に、PDF と構文ファイルを保存します。よろしいですか？",
                                       parent=self):
                return
            if not self.on_save():
                return
            saved = f"版 {s.version} を保存し、"
        data = s.vatb_path.read_text(encoding="utf-8")
        self.clipboard_clear()
        self.clipboard_append(data)
        self.status.configure(text=f"{saved}AI に渡す構文ファイル（仮名化済み）の中身をコピーしました。AI のチャット画面に貼り付けてください。")

    def on_copy_path(self):
        if not self.session.version:
            return
        path = str(self.session.vatb_path)
        self.clipboard_clear()
        self.clipboard_append(path)
        self.status.configure(text=f"構文ファイルのパスをコピーしました：{path}")

    def on_import(self):
        """［貼り付け］：クリップボードの AI の回答を、表に取り込む。"""
        self.grid.commit_edit()
        clip = clipboard.text(self) or ""
        if not vatb.has_separator(clip):
            messagebox.showinfo(APP_NAME, "クリップボードに AI の回答がありません。\n"
                                "AI の画面で、回答のコードブロックのコピーボタンを押してから、［貼り付け］を押してください"
                                "（回答の最初の行に「==== VA Table 文書ID …」の区切りの行が要ります）。", parent=self)
            return
        self.take_in(clip, "回答")

    def take_in(self, answer_text, origin, check_outside=True):
        """AI の回答（または外で書き換えられた構文ファイル）を表に取り込み、保存する。Ctrl+Z 1回で元に戻せる。"""
        try:
            content, r = self.session.review_answer(answer_text)
        except (vatb.NoSeparator, vatb.OtherDocument) as e:
            self.errors.record(e, "AI の回答の取り込み")
            messagebox.showerror(APP_NAME, f"取り込めません。\n{e}", parent=self)
            return False
        self.begin_change()
        name = self.current_sheet.name
        self.session.apply_answer(content)
        names = self.session.book.sheet_names()
        self.sheet_index = names.index(name) if name in names else 0
        self.grid.set_sheet(self.current_sheet)
        self._changed_cells = r.changed_cells
        self._mark_changed()
        self._refresh_dictionary()
        problems = []
        if r.unknown_tokens:
            problems.append("仮名化する語の一覧にない記号（記号のまま入れました）：" + "、".join(r.unknown_tokens))
        if r.lost_tokens:
            problems.append("前の表にあって、なくなった記号：" + "、".join(r.lost_tokens))
        if r.lost_marks:
            problems.append("配置などの記号が変わったセル：\n" + "\n".join(f"　{n} {a}　{t[:30]}" for n, a, t in r.lost_marks[:10]))
        if r.structure:
            problems.append("表の形の変わったところ：\n" + "\n".join("　" + t for t in r.structure[:10]))
        if r.removed_cells:
            more = f"\n　ほか {len(r.removed_cells) - 10} セル" if len(r.removed_cells) > 10 else ""
            problems.append(f"字がなくなったセル（{len(r.removed_cells)}）：\n" + "\n".join(
                f"　{n} {a}　{self.session.dictionary.restore(t)[0][:30]}" for n, a, t in r.removed_cells[:10]) + more)
        for numbers, what in ((r.lost_images, "なくなった図（図の行 [IMAGE] が消えました。PDF からも消えます）"),
                              (r.new_images, "前の表にない番号の図（AI が作った行です。図のデータがないので、枠だけを出します）"),
                              (r.doubled_images, "2つ以上の所に置かれた図")):
            if numbers:
                problems.append(f"{what}：図 " + "・".join(map(str, numbers[:10])))
        if r.unknown_lines:
            problems.append(f"読めなかった行（取り込んでいません。{len(r.unknown_lines)} 行）：\n"
                            + "\n".join("　" + ln[:50] for ln in r.unknown_lines[:5]))
        if problems:
            messagebox.showwarning(APP_NAME, f"AI の{origin}を取り込みました。次の点を確かめてください。\n\n"
                                   + "\n\n".join(problems) + "\n\n取り込む前に戻すときは、Ctrl+Z を押してください。", parent=self)
        grown = self._fit_changed()             # 保存する前に、字が入るように行の高さを広げる
        saved = self.on_save(check_outside=check_outside, allow_unknown=True)
        notes = [f"変わった・増えたセル {len(r.changed_cells)}（右上の青い印）"]
        if r.removed_cells:
            notes.append(f"字がなくなったセル {len(r.removed_cells)}")
        if r.older:
            notes.append(f"前の版（版 {content.version}）をもとにした回答")
        if content.dropped:
            notes.append(f"AI の内部の目印と思われる行 {len(content.dropped)} 行（{content.dropped[0]}）を除きました")
        if grown:
            notes.append(f"字が入るように、行の高さを {grown} 行広げました")
        head = f"AI の{origin}を取り込み、版 {self.session.version} を保存しました。" if saved else \
            f"AI の{origin}を取り込みました（まだ保存していません）。"
        self.changed(head + "　" + "、".join(notes) + "。Ctrl+Z で取り込む前に戻せます。")
        return saved

    def _mark_changed(self):
        """AI の回答で変わったセルに、右上の青い印を付ける（今のシートの分。次に取り込むまで残る）。"""
        cells = getattr(self, "_changed_cells", [])
        self.grid.changed_marks = {key for i, key in cells if i == self.sheet_index and isinstance(key, tuple)}

    def _import_outside(self):
        self._declined_stamp = self.session.outside_stamp()
        return self.take_in(self.session.outside_text(), "用ファイル（外で書き換えたもの）", check_outside=False)

    def _on_focus_in(self, event=None):
        if self._focus_job is None:
            self._focus_job = self.after(300, self._check_outside)

    def _check_outside(self):
        """VA Table の画面に戻ったとき、構文ファイルが外で書き換えられていれば、取り込むかを尋ねる。"""
        self._focus_job = None
        if self._checking_outside or self.tk.call("grab", "current"):
            return
        try:
            if not self.session.vatb_changed_outside() or self.session.outside_stamp() == self._declined_stamp:
                return
        except OSError:
            return
        self._checking_outside = True
        try:
            choice = ChangedOutsideDialog(self, at_save=False).result
            self._declined_stamp = self.session.outside_stamp()
            if choice == "import":
                self._import_outside()
        finally:
            self._checking_outside = False


__all__ = ["AiMixin", "address"]
