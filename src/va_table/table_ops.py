"""表の操作（セルの字・書式・罫線・列の幅と行の高さ・行と列の挿入と削除・コネクタ・コピーと貼り付け・元に戻す・シート）。

メインの画面（app.MainWindow）の部品（mixin）。表を変える操作は、すべて begin_change（Ctrl+Z の記録）→ 変える → changed の順にする。
"""
import copy
import re
from tkinter import TclError, messagebox

from . import APP_NAME, filtering, marks
from .book import (BORDER_COMMAND, BORDER_NONE, MAX_SIZE_MM, MIN_SIZE_MM, Connector, Sheet, check_connector,
                   col_name, range_address, validate_name)
from .dialogs import AreaDialog, FilterDialog, NameDialog
from .fields import format_number, parse_number
from .layout import page_plan

UNDO_LIMIT = 100        # Ctrl+Z で戻せる回数


class TableMixin:

    # ======================================================================
    # 元に戻す・やり直す（表・仮名化した語・選んでいるシートを、まとめて戻す）
    # ======================================================================

    def _snapshot(self):
        g = self.grid
        return (self.session.book.copy(), copy.deepcopy(self.session.dictionary), self.sheet_index,
                (g.anchor, g.cursor))

    def begin_change(self):
        """表を変える前に呼ぶ（今の形を Ctrl+Z の記録に入れる）。"""
        self._undo.append(self._snapshot())
        del self._undo[:-UNDO_LIMIT]
        self._redo.clear()
        self._fit_from = self._undo[-1][0]      # 変えた後に、行の高さを確かめる行を、この形と比べて決める

    def _fit_changed(self):
        """変えた字・折り返し・列の幅・字の大きさに合わせて、字が入らない行の高さを広げる（2026-11-29 班長指示）。begin_change の
        後に1回だけ働く（元に戻す・行の高さを利用者が変えたときは、広げ直さない）。広げた行の数を返す。"""
        before, self._fit_from = self._fit_from, None
        if before is None:
            return 0
        old = {s.name: s for s in before.sheets}
        return sum(self.session.fit_rows(s, s.rows_to_fit(old.get(s.name))) for s in self.session.book.sheets)

    def changed(self, status=None):
        """表を変えた後に呼ぶ（行の高さを合わせ、画面・プレビュー・題を新しくする）。"""
        grown = self._fit_changed()
        if grown:
            status = (status or "") + f"字が入るように、行の高さを {grown} 行広げました。"
        if any([filtering.drop_unreachable(s) for s in self.session.book.sheets]):
            status = (status or "") + "▼がなくなったので、フィルタを解除しました。"
        self.grid.redraw()
        self._refresh_sheets()
        self._update_title()
        self._show_cell_info()
        self.refresh(delay=True)
        if status:
            self.status.configure(text=status)

    def _restore(self, snap):
        book, dictionary, index, (anchor, cursor) = snap
        self._fit_from = None
        # フィルタは画面だけのものなので、元に戻さず、今のままにする。フィルタの字は、戻した後の記号の付け方に直す（仮名化を
        # 元に戻すと、記号の字のままでは、どの行にも合わなくなるため）
        now, real = self.session.book.sheets, self.session.dictionary.restore
        filters = {s.name: {c: {dictionary.pseudonymize(real(v)[0]) for v in allowed} for c, allowed in s.filters.items()}
                   for s in now}
        for s in book.sheets:
            s.filters, s.hidden = filters.get(s.name, {}), set()
            if s.filters:
                filtering.apply(s)
        self.session.book, self.session.dictionary = book, dictionary
        self.sheet_index = min(index, len(book.sheets) - 1)
        self.grid.set_sheet(self.current_sheet)
        s = self.current_sheet
        clamp = lambda p: (min(p[0], s.rows - 1), min(p[1], s.cols - 1))
        self.grid.sel.set(clamp(anchor), clamp(cursor))
        self._refresh_dictionary()
        self.changed()

    def on_undo(self):
        self.grid.commit_edit()
        if not self._undo:
            return
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        self.status.configure(text="元に戻しました。")

    def on_redo(self):
        self.grid.commit_edit()
        if not self._redo:
            return
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        self.status.configure(text="やり直しました。")

    def clear_history(self):
        self._undo, self._redo = [], []

    # ======================================================================
    # シート
    # ======================================================================

    @property
    def current_sheet(self):
        return self.session.book.sheets[self.sheet_index]

    def show_sheet(self, index):
        self.grid.commit_edit()
        index = max(0, min(index, len(self.session.book.sheets) - 1))
        if index == self.sheet_index and self.grid.sheet is self.current_sheet:
            return
        self.sheet_index = index
        self.grid.set_sheet(self.current_sheet)
        self._refresh_sheets()
        self._show_cell_info()
        self.refresh()

    def show_cell(self, index, r, c):
        self.show_sheet(index)
        self.grid.select(r, c)

    def on_add_sheet(self):
        self.grid.commit_edit()
        book = self.session.book
        name = NameDialog(self, "シートの追加", book.new_sheet_name(),
                          lambda n: validate_name(n, book.sheet_names())).result
        if name is None:
            return
        self.begin_change()
        book.sheets.insert(self.sheet_index + 1, Sheet(name=name))
        self.sheet_index += 1
        self.grid.set_sheet(self.current_sheet)
        self.changed(f"シート「{name}」を足しました。")
        self.refresh()

    def on_rename_sheet(self):
        self.grid.commit_edit()
        book, sheet = self.session.book, self.current_sheet
        others = [n for n in book.sheet_names() if n != sheet.name]
        name = NameDialog(self, "シートの名前の変更", sheet.name, lambda n: validate_name(n, others)).result
        if name is None or name == sheet.name:
            return
        self.begin_change()
        self._fit_from = None       # 名前を変えるだけなので、行の高さは確かめない
        sheet.name = name
        self.changed(f"シートの名前を「{name}」にしました。")

    def on_delete_sheet(self):
        self.grid.commit_edit()
        book = self.session.book
        if len(book.sheets) <= 1:
            messagebox.showinfo(APP_NAME, "シートが1つだけのときは、削除できません。", parent=self)
            return
        name = self.current_sheet.name
        if not messagebox.askyesno(APP_NAME, f"シート「{name}」を削除しますか？\n（Ctrl+Z で元に戻せます）", parent=self):
            return
        self.begin_change()
        del book.sheets[self.sheet_index]
        self.sheet_index = min(self.sheet_index, len(book.sheets) - 1)
        self.grid.set_sheet(self.current_sheet)
        self.changed(f"シート「{name}」を削除しました。")
        self.refresh()

    def on_move_sheet(self, step):
        self.grid.commit_edit()
        sheets = self.session.book.sheets
        k = self.sheet_index + step
        if not 0 <= k < len(sheets):
            return
        self.begin_change()
        sheets[self.sheet_index], sheets[k] = sheets[k], sheets[self.sheet_index]
        self.sheet_index = k
        self.changed()
        self.refresh()

    # ======================================================================
    # セルの字
    # ======================================================================

    def set_cell_text(self, r, c, text):
        """セルの字を入れる（仮名化した語は記号にする）。"""
        text = self.session.dictionary.pseudonymize(text)
        if text == self.current_sheet.text(r, c):
            self.grid.redraw()
            return
        self.begin_change()
        self.current_sheet.set_text(r, c, text)
        self.grid.changed_marks.discard((r, c))
        self.changed()

    def replace_all(self, word, new):
        """すべてのシートのセルの字の word を new に置き換え、置き換えた数を返す。"""
        self.grid.commit_edit()
        book = self.session.book
        count = sum(t.count(word) for s in book.sheets for t in s.cells.values())
        if not count:
            return 0
        self.begin_change()
        for s in book.sheets:
            for key in list(s.cells):
                s.set_text(*key, self.session.dictionary.pseudonymize(s.cells[key].replace(word, new)))
        self.changed(f"{count} か所を置き換えました。")
        return count

    def on_delete(self):
        """Delete：選んだコネクタを消す。コネクタを選んでいなければ、選んだセルの字を消す（罫線は残す。Excel と同じ）。"""
        g, s = self.grid, self.current_sheet
        if g.connector is not None:
            self.begin_change()
            del s.connectors[g.connector]
            g.sel.single()
            self.changed("線を削除しました。")
            return
        cells = [k for k in g.selected_cells() if s.text(*k)]
        if not cells:
            return
        self.begin_change()
        for k in cells:
            s.set_text(*k, "")
        self.changed()

    def _apply_to_cells(self, func, status=None):
        """選んだセル（字のあるもの）の字を func(字) にする。"""
        s = self.current_sheet
        cells = [k for k in self.grid.selected_cells() if s.text(*k)]
        new = {k: func(s.text(*k)) for k in cells}
        if all(new[k] == s.text(*k) for k in cells):
            return False
        self.begin_change()
        for k, t in new.items():
            s.set_text(*k, t)
        self.changed(status)
        return True

    # ---------- 書式（行頭の記号・字の記号。VA Document と同じ記号） ----------

    def on_wrap(self, mark):
        """［太字］［傍点］［蛍光ペン］。入力欄で字を選んでいれば、その字を囲む。そうでなければ、選んだセルの字全体を囲む。"""
        ed = self.grid.editor
        if ed is not None:
            try:
                start, end = ed.index("sel.first"), ed.index("sel.last")
            except TclError:
                start = end = None
            text = self.grid.editor_text()
            if start is not None:
                a, b = _offset(ed, start), _offset(ed, end)
                new, a, b = marks.wrap_selection(text, a, b, mark)
            else:
                new = marks.toggle_wrap(text, mark)
                a, b = 0, len(new)
            _set_editor(ed, new, a, b)
            return
        self._apply_to_cells(lambda t: marks.toggle_wrap(t, mark))

    def on_highlight(self):
        """［蛍光ペン］（Ctrl+Alt+H）。Word と同じく、字を選んでいれば（入力欄で選んだ字、または2つ以上のセル）、すぐ付ける。
        選んでいなければ（セル1つだけ）、蛍光ペンの状態にし、その後にマウスで選んだ範囲の字に付ける（2026-11-30 班長指示
        「ボタンを押してから範囲を選ぶ」）。蛍光ペンの状態は、もう一度押すか、Esc を押すか、字を直し始めるとやめる。"""
        if self.grid.pen:
            self.set_pen(False)
            return
        ed = self.grid.editor
        if (ed.tag_ranges("sel") if ed is not None else len(self.grid.selected_cells()) > 1):
            self.on_wrap("==")
            return
        self.grid.commit_edit()
        self.set_pen(True)

    def set_pen(self, on):
        self.grid.set_pen(on)
        self.highlight_button.state(["pressed"] if on else ["!pressed"])
        self.status.configure(text="蛍光ペン：選んだ範囲の字に付けます（付いていれば外します）。やめるときは、もう一度［蛍光ペン］を"
                                   "押すか、Esc を押してください。" if on else "")

    def on_pen_stroke(self):
        """蛍光ペンの状態で、マウスで範囲を選び終えたとき。"""
        if not self._apply_to_cells(lambda t: marks.toggle_wrap(t, "==")):
            self.status.configure(text="蛍光ペン：字のあるセルを選んでください。やめるときは、もう一度［蛍光ペン］を押すか、"
                                       "Esc を押してください。")

    def on_distribute(self):
        ed = self.grid.editor
        if ed is not None:
            text = self.grid.editor_text()
            try:
                a, b = _offset(ed, ed.index("sel.first")), _offset(ed, ed.index("sel.last"))
                new, a, b = marks.distribute_selection(text, a, b)
            except TclError:
                new = marks.toggle_distribute(text)
                a, b = 0, len(new)
            _set_editor(ed, new, a, b)
            return
        self._apply_to_cells(marks.toggle_distribute)

    def on_align(self, align):
        """［中央］［右］：セルの字の先頭の配置の記号を付け替える（もう一度押すと外す）。空のセルにも付ける
        （後から打つ字の配置）。"""
        ed = self.grid.editor
        if ed is not None:
            new = marks.toggle_align(self.grid.editor_text(), align)
            _set_editor(ed, new, len(new), len(new))
            return
        s = self.current_sheet
        cells = self.grid.selected_cells()
        texts = [s.text(*k) for k in cells]
        # 選んだセルがすべて同じ記号なら外し、そうでなければ、その記号にそろえる（VA Document の配置のボタンと同じ）
        remove = all(marks.split_lead(t).align == align for t in texts)
        self.begin_change()
        for k, t in zip(cells, texts):
            lead = marks.split_lead(t)
            s.set_text(*k, marks.join_lead("" if remove else align, lead.indent, lead.body))
        self.changed()

    def on_indent(self):
        ed = self.grid.editor
        if ed is not None:
            new = marks.toggle_indent(self.grid.editor_text())
            _set_editor(ed, new, len(new), len(new))
            return
        s = self.current_sheet
        cells = self.grid.selected_cells()
        texts = [s.text(*k) for k in cells]
        remove = all(marks.split_lead(t).indent for t in texts)
        self.begin_change()
        for k, t in zip(cells, texts):
            lead = marks.split_lead(t)
            s.set_text(*k, marks.join_lead(lead.align, 0 if remove else 1, lead.body))
        self.changed()

    # ---------- 各ページに繰り返す見出し（右クリックのメニュー。2026-11-29 班長指示） ----------

    def is_title_lines(self, axis):
        """選んでいる行（列）が、すべて、各ページに繰り返す見出しに入っているか。"""
        span = getattr(self.current_sheet, "title_rows" if axis == "row" else "title_cols")
        lines = self.selected_lines(axis)
        return span is not None and bool(lines) and span[0] <= lines[0] and lines[-1] <= span[1]

    def on_title_lines(self, axis):
        """［この行（列）を各ページの見出しにする］：選んだ行（列）の始めから終わりまでを、見出しにする。すでに見出しの行（列）
        で選ぶと、行（列）の見出しをやめる（見出しは、行・列それぞれ、続いた1か所。Excel の「印刷タイトル」と同じ）。"""
        self.grid.commit_edit()
        s = self.current_sheet
        word, side, box = ("行", "上", "縦") if axis == "row" else ("列", "左", "横")
        attr = "title_rows" if axis == "row" else "title_cols"
        lines = self.selected_lines(axis)
        new = None if self.is_title_lines(axis) else (lines[0], lines[-1])
        if new == getattr(s, attr):
            return
        self.begin_change()
        self._fit_from = None       # 見出しを決めても、セルの字の入り方は変わらない
        setattr(s, attr, new)
        if axis == "row":
            filtering.clear(s)      # ▼の付く行が変わるので、絞り込みはやめる
        if new is None:
            self.changed(f"{word}の見出しの繰り返しをやめました。")
        else:
            plan = page_plan(s, self.session.settings)
            pages = len(plan[7] if axis == "row" else plan[6])
            message = (f"{_spans(word, list(range(new[0], new[1] + 1)))}を、各ページの見出しにしました"
                       f"（次のページからも、{side}に繰り返して出します）。")
            if pages == 1:
                message += f"今は{box}が1ページなので、繰り返しは出ません（レイアウトの［{box}］でページ数を増やすと出ます）。"
            if axis == "row" and filtering.area(s) is not None:
                message += "見出しの行の▼で、並べ替えとフィルタができます。"
            self.changed(message)
        self.grid.body.focus_set()

    # ---------- フィルタと並べ替え（見出しの行の▼。2026-11-29 班長指示） ----------

    def on_filter_button(self, col):
        """見出しの行の▼を押した：並べ替えるか、フィルタを掛ける。"""
        self.grid.commit_edit()
        s = self.current_sheet
        a = filtering.area(s)
        if a is None or col not in a.cols:
            return
        if filtering.blocking_lines(s, a):
            messagebox.showinfo(APP_NAME, "見出しの行より下に線（コネクタ）か斜線があるため、並べ替えとフィルタはできません"
                                "（行を動かすと、線や斜線の位置がずれるため）。", parent=self)
            return
        real = lambda text: self.session.dictionary.restore(text)[0]
        values = filtering.values(s, a, col, real)
        checked = set(values) & s.filters[col] if col in s.filters else set(values)
        name = filtering.shown(s.text(a.head, col)) or f"{col_name(col)} 列"
        result = FilterDialog(self, name, values, checked).result
        if result is None:
            return
        kind, chosen = result
        if kind in ("asc", "desc"):
            self.sort_column(col, kind == "desc")
            return
        filters = dict(s.filters)
        if kind == "clear":
            filters.pop(col, None)
        else:
            filters[col] = set(chosen)
        if filters == s.filters:
            return
        self._set_filters(filters, a)

    def _set_filters(self, filters, a):
        s = self.current_sheet          # フィルタは画面だけのもの（PDF・構文ファイル・Ctrl+Z の記録には入れない）
        s.filters = filters
        if filters:
            filtering.apply(s)
        else:
            filtering.clear(s)
        self._filter_changed(a)

    def _filter_changed(self, a):
        """フィルタを変えた後：表を描き直し、何行を出しているかを知らせる。"""
        s, g = self.current_sheet, self.grid
        r, c = g.cursor
        if r in s.hidden and a is not None:
            r = a.head
        g.sel.set((r, c))
        if s.filters:
            message = (f"{len(a.rows)} 行のうち {len(a.rows) - len(s.hidden)} 行を見せています（画面だけです。PDF には、すべての行が"
                       "出ます）。")
        else:
            message = "フィルタを解除して、すべての行を出しました。"
        g.redraw()
        self._show_cell_info()
        self.status.configure(text=message)
        g.see(r, c)

    def sort_column(self, col, descending):
        """col 列の順に、データの行を並べ替える（Ctrl+Z で戻せる）。"""
        s = self.current_sheet
        a = filtering.area(s)
        real = lambda text: self.session.dictionary.restore(text)[0]
        self.begin_change()
        self._fit_from = None       # 行の高さは、行と一緒に動かす
        if not filtering.sort(s, a, col, descending, real):
            self._undo.pop()
            self.status.configure(text="並びは変わりません。")
            return
        self.grid.changed_marks = set()
        filtering.apply(s)
        self.changed(f"{len(a.rows)} 行を{'降順' if descending else '昇順'}に並べ替えました（Ctrl+Z で元に戻せます）。")

    def _filtered_refuse(self, what):
        """フィルタで行を隠している間は、隠れた行も変わってしまう操作を断る。断ったら True。"""
        if not self.current_sheet.hidden:
            return False
        messagebox.showinfo(APP_NAME, f"フィルタで行を隠している間は、{what}できません。じょうごの形の▼を押して、"
                            "［この列のフィルタを解除］してから、もう一度お試しください。", parent=self)
        return True

    def on_title(self):
        """［表題］：今のシートの表の上に置く表題を決める（表のセルではなく、ヘッダー・フッターと同じようにシートごとに決める。
        2026-11-29 班長指示）。配置は文書の種類で決まるので、画面では選ばない。"""
        self.grid.commit_edit()
        s = self.current_sheet
        note = ("このシートの最初のページの、表の上に1行で出します。配置は、レイアウトの「文書の種類」で決まります。\n"
                "太字（**語**）などの記号も使えます。消すときは、空にして［OK］を押してください。")
        result = AreaDialog(self, "表題", s.title, None, note,
                            self.register_in_dialog if self.ai_shown() else None).result
        if result is None:
            return
        new = self.session.dictionary.pseudonymize(marks.split_lead(result[0]).body.strip())
        if new == s.title:
            return
        self.begin_change()
        self._fit_from = None       # 表題を変えても、セルの字の入り方は変わらない
        s.title = new
        self.changed(f"表題を{'変えました（表の上に出ます。プレビューで確かめてください）' if new else '消しました'}。")

    def on_area(self, part):
        """［ヘッダー］［フッター］：今のシートのページの上・下の余白に出す字を決める。"""
        self.grid.commit_edit()
        s = self.current_sheet
        lead = marks.split_lead(getattr(s, part))
        title, where = (("ヘッダー", "上の余白の、右上のページ番号の行の1行下") if part == "header"
                        else ("フッター", "下の余白の、中下・右下のページ番号の行の1行上"))
        note = (f"このシートのページの{where}に出します（「別紙」などに使います）。\n"
                "太字（**語**）などの記号も使えます。消すときは、空にして［OK］を押してください。")
        result = AreaDialog(self, title, lead.body, lead.align if lead.align in (marks.CENTER, marks.RIGHT) else "",
                            note, self.register_in_dialog if self.ai_shown() else None).result
        if result is None:
            return
        text, align = result
        new = self.session.dictionary.pseudonymize(marks.join_lead(align, 0, text) if text else "")
        if new == getattr(s, part):
            return
        self.begin_change()
        setattr(s, part, new)
        self.changed(f"{title}を{'変えました' if new else '消しました'}。")

    # ---------- 列の幅・行の高さ・行と列 ----------

    def selected_lines(self, axis):
        """選んでいる範囲（Ctrl で足した範囲も）の列（axis="col"）・行（"row"）の番号（小さい順）。"""
        return self.grid.sel.lines(axis, self.current_sheet)

    def on_size_box(self, axis):
        """［列の幅］［行の高さ］の欄で Enter：選んでいるすべての列の幅（行の高さ）を、欄の値（mm）にする。"""
        box = self.col_width_box if axis == "col" else self.row_height_box
        what = "列の幅" if axis == "col" else "行の高さ"
        s = self.current_sheet
        sizes = s.col_widths if axis == "col" else s.row_heights
        v = parse_number(box.get(), "mm")
        if v is None or not MIN_SIZE_MM <= v <= MAX_SIZE_MM:
            messagebox.showinfo(APP_NAME, f"{what}は、{format_number(MIN_SIZE_MM)}〜{format_number(MAX_SIZE_MM)} の数字（mm）で入れてください。",
                                parent=self)
            self._sync_size_boxes()
            return "break"
        v = round(v, 1)
        self.grid.commit_edit()
        lines = self.selected_lines(axis)
        if any(sizes[k] != v for k in lines):
            self.begin_change()
            for k in lines:
                sizes[k] = v
            self.changed(f"{_spans('列' if axis == 'col' else '行', lines)}の{'幅' if axis == 'col' else '高さ'}を {format_number(v)} mm にしました。")
        self._sync_size_boxes()
        self.grid.body.focus_set()
        return "break"

    def on_autofit(self, axis, lines):
        """列の名前・行の番号の境目のダブルクリック：列の幅（行の高さ）を字に合わせる（Excel と同じ。2026-11-29 班長指示）。"""
        s = self.current_sheet
        sizes = s.col_widths if axis == "col" else s.row_heights
        new = self.session.autofit_sizes(s, axis, lines)
        what = f"{_spans('列' if axis == 'col' else '行', lines)}の{'幅' if axis == 'col' else '高さ'}"
        if not new:
            self.status.configure(text=f"{what}は、変えるところがありません。")
            return
        self.begin_change()
        for k, v in new.items():
            sizes[k] = v
        self.changed(f"{what}を字に合わせました。")
        self._sync_size_boxes()

    def _single_range(self, what):
        """Ctrl で離れた範囲を足しているときは、使えないことを知らせて False を返す（Excel と同じ）。"""
        if len(self.grid.ranges()) == 1:
            return True
        messagebox.showinfo(APP_NAME, f"離れた範囲を選んでいるときは、{what}できません。\n"
                            "1つの範囲を選んでから、もう一度お試しください。", parent=self)
        return False

    def on_insert(self, axis):
        self.grid.commit_edit()
        if self._filtered_refuse("行や列を挿入") or not self._single_range("挿入"):
            return
        s = self.current_sheet
        r1, c1, r2, c2 = self.grid.selection()
        self.begin_change()
        self._fit_from = None       # 行・列の挿入と削除では、字の入り方は変わらない
        n = s.insert_rows(r1, r2 - r1 + 1) if axis == "row" else s.insert_cols(c1, c2 - c1 + 1)
        if not n:
            self._undo.pop()
            messagebox.showinfo(APP_NAME, "これ以上、増やせません。", parent=self)
            return
        self.changed(f"{'行' if axis == 'row' else '列'}を {n} つ挿入しました。")

    def on_delete_lines(self, axis):
        self.grid.commit_edit()
        if self._filtered_refuse("行や列を削除") or not self._single_range("削除"):
            return
        s = self.current_sheet
        r1, c1, r2, c2 = self.grid.selection()
        self.begin_change()
        self._fit_from = None       # 行・列の挿入と削除では、字の入り方は変わらない
        n = s.delete_rows(r1, r2 - r1 + 1) if axis == "row" else s.delete_cols(c1, c2 - c1 + 1)
        if not n:
            self._undo.pop()
            return
        g = self.grid
        g.sel.set((min(r1, s.rows - 1), min(c1, s.cols - 1)))
        self.changed(f"{'行' if axis == 'row' else '列'}を {n} つ削除しました（Ctrl+Z で元に戻せます）。")

    # ---------- 罫線 ----------

    def on_border(self, command):
        """［罫線］のメニューの項目（book.BORDER_COMMANDS の名前。「下罫線」など）で、罫線を引く・消す。線の種類は項目で決まる
        （Excel と同じ。コネクタの［線の種類］は使わない。2026-11-28 班長指示）。Ctrl で離れた範囲を足していれば、範囲ごとに
        引く（外枠なら、範囲ごとの外枠。Excel と同じ）。［枠なし］は斜線も消す（Excel の［枠なし］が斜線も消すのと同じ）。
        斜線の項目（引き方が斜線の向きの組）は on_diagonal に渡す。"""
        self.grid.commit_edit()
        _, _, mode, kind, _ = BORDER_COMMAND[command]
        if isinstance(mode, tuple):
            self.on_diagonal(command, mode)
            return
        s = self.current_sheet
        before = (dict(s.hlines), dict(s.vlines), list(s.diagonals))
        trial = Sheet(col_widths=list(s.col_widths), row_heights=list(s.row_heights), hlines=dict(s.hlines),
                      vlines=dict(s.vlines), diagonals=list(s.diagonals))
        for r1, c1, r2, c2 in self.grid.ranges():
            trial.set_borders(r1, c1, r2, c2, mode, kind)
        if (trial.hlines, trial.vlines, trial.diagonals) == before:
            return
        self.begin_change()
        s.hlines, s.vlines, s.diagonals = trial.hlines, trial.vlines, trial.diagonals
        self.changed(f"{command}を引きました。" if mode != BORDER_NONE else "罫線を消しました。")

    def on_text_wrap(self):
        """［文字列を折り返す］：選んだセル（Ctrl で足した範囲も）を、チェックに合わせて、折り返す・折り返さないにする（Excel と
        同じ。2026-11-28 班長指示）。字のないセルにも当てる（後から打つ字に効く）。"""
        self.grid.commit_edit()
        s = self.current_sheet
        on = bool(self.wrap_var.get())
        cells = set(self.grid.selected_cells())
        new = (s.wrap | cells) if on else (s.wrap - cells)
        if new != s.wrap:
            self.begin_change()
            s.wrap = new
            self.changed("字を折り返すようにしました。" if on else "字を折り返さないようにしました。")
        self.grid.body.focus_set()

    def on_line_kind(self, event=None):
        """コネクタの［線の種類］を選んだとき：コネクタを選んでいれば、その線の種類を変える。"""
        g = self.grid
        if g.connector is not None:
            k = self.current_sheet.connectors[g.connector]
            if k.kind != self.line_kind.get():
                self.begin_change()
                k.kind = self.line_kind.get()
                self.changed()
        self.grid.body.focus_set()

    # ---------- コネクタ（家系図の線。VAコネクトと同じ引き方） ----------

    def on_connect(self, direction):
        self.grid.commit_edit()
        if self._filtered_refuse("線を引くことは"):
            return
        g = self.grid
        ends = g.connector_ends()
        if ends is None:
            messagebox.showinfo(APP_NAME, "始点と終点のセルを選択してください。\n"
                                "始点のセル（範囲）を選び、Ctrl キーを押しながら終点のセル（範囲）を選んでから押します。",
                                parent=self)
            return
        start, end = ends
        why = check_connector(direction, start, end)
        if why:
            messagebox.showinfo(APP_NAME, why, parent=self)
            return
        k = Connector(start[0], start[1], end[0], end[1], direction, bool(self.from_center_var.get()),
                      bool(self.corner_var.get()), self.line_kind.get(), start[2], start[3], end[2], end[3],
                      bool(self.cross_var.get()))
        s = self.current_sheet
        self.begin_change()
        s.connectors.append(k)
        self.cross_var.set(False)       # ［×を付ける］は、引いた線だけに効かせ、毎回外す（2026-12-05 班長指示）
        g.sel.select_connector(len(s.connectors) - 1)
        self.changed(f"{range_address(*start)} から {range_address(*end)} へ線を引きました（Delete で削除できます）。")

    def on_diagonal(self, command, ways):
        """［罫線］のメニューの［右下がり斜線］［右上がり斜線］：選んだ範囲（Ctrl で足した範囲も、範囲ごと）の全体の
        対角に斜線を引く（家系図で亡くなった人の箱。2026-12-05 班長指示）。選んだ範囲にその斜線があれば、引かずに消す
        （同じ項目で消せるように。Sheet.toggle_diagonals）。"""
        self.grid.commit_edit()
        if self._filtered_refuse("斜線を引くことは"):
            return
        s = self.current_sheet
        self.begin_change()
        drawn = s.toggle_diagonals(self.grid.ranges(), ways)
        self.changed(f"［{command}］を引きました（もう一度選ぶと消せます）。" if drawn else f"［{command}］を消しました。")

    # ======================================================================
    # コピー・切り取り・貼り付け（タブ区切りの字。Excel のセルのコピーと同じ形）
    # ======================================================================

    def _focus_is_text(self):
        w = self.focus_get()
        return w is not None and w.winfo_class() in ("Text", "TEntry", "Entry", "TSpinbox", "TCombobox")

    def on_copy_cells(self, cut=False):
        if self._focus_is_text():
            return False
        if not self._single_range("切り取り" if cut else "コピー"):
            return True
        s = self.current_sheet
        r1, c1, r2, c2 = self.grid.selection()
        shown = s.shown_rows(r1, r2)
        rows = []
        for r in shown:
            rows.append("\t".join(_tsv_cell(s.text(r, c)) for c in range(c1, c2 + 1)))
        self.clipboard_clear()
        self.clipboard_append("\r\n".join(rows) + "\r\n")
        if cut:
            cells = [(r, c) for r in shown for c in range(c1, c2 + 1) if s.text(r, c)]
            if cells:
                self.begin_change()
                for k in cells:
                    s.set_text(*k, "")
                self.changed("切り取りました。")
        else:
            self.status.configure(text="コピーしました（仮名化した語は、記号のままです）。")
        return True

    def on_paste_cells(self):
        if self._focus_is_text():
            return False
        try:
            data = self.clipboard_get()
        except TclError:
            return True
        rows = parse_tsv(data)
        if not rows:
            return True
        s = self.current_sheet
        r0, c0 = self.grid.selection()[:2]
        # 絞り込んでいるときは、見えている行に順に貼る（隠れた行は変えない）
        targets = s.shown_rows(r0)[:len(rows)]
        targets += range(s.rows, s.rows + len(rows) - len(targets))     # 足りない分は、下に行を足す
        need_r, need_c = targets[-1] + 1, c0 + max(len(row) for row in rows)
        self.begin_change()
        if need_r > s.rows:
            s.insert_rows(s.rows, need_r - s.rows)
        if need_c > s.cols:
            s.insert_cols(s.cols, need_c - s.cols)
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                if targets[i] < s.rows and c0 + j < s.cols:
                    s.set_text(targets[i], c0 + j, self.session.dictionary.pseudonymize(text))
        g = self.grid
        g.sel.set((r0, c0), (min(targets[-1], s.rows - 1), min(c0 + max(len(row) for row in rows) - 1, s.cols - 1)))
        self.changed("貼り付けました（仮名化した語は、記号にしました）。")
        return True


def _spans(name, indices):
    """列・行の番号の並び（小さい順）を、続いている所ごとにまとめた名前にする（"B〜D・F 列"、"2・4〜5 行目"）。"""
    label = col_name if name == "列" else (lambda k: str(k + 1))
    runs = []
    for k in indices:
        if runs and k == runs[-1][1] + 1:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    text = "・".join(label(a) if a == b else f"{label(a)}〜{label(b)}" for a, b in runs)
    return f"{text} 列" if name == "列" else f"{text} 行目"


def _offset(text_widget, index):
    """Text の位置（"1.3"）を、字の何字目かにする。"""
    return len(text_widget.get("1.0", index))


def _set_editor(ed, text, a, b):
    ed.delete("1.0", "end")
    ed.insert("1.0", text)
    ed.tag_remove("sel", "1.0", "end")
    if a != b:
        ed.tag_add("sel", f"1.0+{a}c", f"1.0+{b}c")
    ed.mark_set("insert", f"1.0+{b}c")
    ed.focus_set()


def _tsv_cell(text):
    if any(ch in text for ch in '\t\n"'):
        return '"' + text.replace('"', '""') + '"'
    return text


def parse_tsv(data):
    """タブ区切りの字（Excel のセルのコピー）を、行と列の並びにする。" で囲んだ字の中の改行・タブはセルの字とする。"""
    data = data.replace("\r\n", "\n").replace("\r", "\n")
    if data.endswith("\n"):
        data = data[:-1]
    rows, row, cell, i, quoted = [], [], [], 0, False
    while i < len(data):
        ch = data[i]
        if quoted:
            if ch == '"' and i + 1 < len(data) and data[i + 1] == '"':
                cell.append('"')
                i += 2
                continue
            if ch == '"':
                quoted = False
            else:
                cell.append(ch)
        elif ch == '"' and not cell:
            quoted = True
        elif ch == "\t":
            row.append("".join(cell))
            cell = []
        elif ch == "\n":
            row.append("".join(cell))
            rows.append(row)
            row, cell = [], []
        else:
            cell.append(ch)
        i += 1
    row.append("".join(cell))
    rows.append(row)
    return [[re.sub(r"[\x00-\x08\x0b-\x1f]", "", t) for t in r] for r in rows]
