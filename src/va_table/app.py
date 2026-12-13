"""VA Table の画面（tkinter・ttk）。VA Document の画面の作りを、表に合わせて直したもの。

・上にリボン（ウィンドウの幅いっぱい）、その下の左から、シートの一覧（VA Document のナビゲーションに当たる）、プレビュー（PDF）、
  表（VA Document のエディターに当たる）と仮名リストを置く。
・表は常に仮名（記号）で表示し、実名はプレビューで見る（VA Document と同じ）。
・プレビューは、組んだ PDF（メモリの中で作る）の、今のシートのページを画像にして表示する。表を一時ファイルに書かない。
・部品（mixin）を混ぜて使う：リボン（app_ribbon.py）、プレビュー（preview.py）、ヘルプと診断情報（help_ops.py）、
  表の操作（table_ops.py・format_ops.py・copy_ops.py・filter_ops.py・line_ops.py・image_ops.py）、
  ファイルの操作（file_ops.py）、AI 連携（ai_ops.py）。
・外部と通信しない。クリップボードは、利用者が操作したときだけ使う。
"""
import os
import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont, messagebox, ttk

from . import APP_NAME, APP_USER_MODEL_ID, FILE_STEM, config, diagnostics, marks, printing, theme, tooltip, vatb
from .ai_ops import AiMixin
from .app_ribbon import RibbonMixin
from .book import MAX_FONT_SIZE, MAX_PAGES, MIN_FONT_SIZE
from .cells import range_address
from .copy_ops import CopyMixin
from .dialogs import OptionsDialog
from .doctypes import DOC_TYPES, ORIENTATION_LABELS, PAGE_NUMBER_LABELS
from .fields import format_number, parse_number
from .file_ops import FileMixin
from .filter_ops import FilterMixin
from .find_dialog import FindDialog
from .format_ops import FormatMixin
from .grid import Grid, ranges_label
from .help_ops import HelpMixin
from .icons import IconSet
from .image_ops import ImageMixin
from .layout import page_plan
from .line_ops import LineMixin
from .preview import PREVIEW_DEFAULT_WIDTH, PreviewMixin
from .session import Session
from .table_ops import TableMixin

NEW_NAME = "新しい文書"
SHEETS_WIDTH = 150
TABLE_MIN_WIDTH = 420


def _on_screen(geometry):
    """「幅x高さ+x+y」のウィンドウの題名の辺りが、今つながっている画面の上にあるか（外したモニターに出ないように）。"""
    m = re.match(r"(\d+)x(\d+)([+-]-?\d+)([+-]-?\d+)$", geometry)
    if not m:
        return False
    w, h = int(m.group(1)), int(m.group(2))
    x, y = int(m.group(3).lstrip("+")), int(m.group(4).lstrip("+"))
    if w < 300 or h < 200:
        return False
    px, py = x + min(w // 2, 200), y + 15
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        monitor_from_point = ctypes.windll.user32.MonitorFromPoint
        monitor_from_point.argtypes = [wintypes.POINT, wintypes.DWORD]
        monitor_from_point.restype = wintypes.HANDLE
        return bool(monitor_from_point(wintypes.POINT(px, py), 0))
    return 0 <= px and 0 <= py


def window_icon_path():
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "assets" / f"{FILE_STEM}.ico"


class MainWindow(RibbonMixin, PreviewMixin, HelpMixin, TableMixin, FormatMixin, CopyMixin, FilterMixin, LineMixin,
                 ImageMixin, FileMixin, AiMixin, tk.Tk):
    def __init__(self, cfg=None, open_path=None):
        super().__init__()
        self.errors = diagnostics.ErrorLog()
        theme.apply_theme(self)
        self.cfg = cfg or config.load()
        # シートの一覧・仮名リストの書体・字の大きさ・行の間隔（オプション。2026-11-28 班長指示）
        theme.apply_nav_prefs(self, self.cfg.list_font_family, self.cfg.list_font_size, self.cfg.list_line_spacing_pt)
        self.session = Session(self.cfg)
        self.sheet_index = 0
        self._undo, self._redo = [], []
        self._fit_from = None           # 行の高さを確かめる前の形（table_ops._fit_changed）
        self._refresh_job = None
        self._preview_doc = None
        self._preview_layout = None
        self._preview_image = None
        self._last_printer = ""
        self._ai_forced = False
        self._focus_job = None
        self._checking_outside = False
        self._declined_stamp = None
        self._find_dialog = None
        self._changed_cells = []
        self._normal_geometry = None
        self._set_icon()
        scale = max(1.0, self.winfo_fpixels("1i") / 96)
        self.geometry(f"{round(1500 * scale)}x{round(900 * scale)}")
        self.minsize(round(900 * scale), round(600 * scale))
        try:
            self.icons = IconSet(self)
        except Exception:
            self.icons = None
        self._build()
        self._restore_window()
        self._tooltips = tooltip.attach(self)
        if self.icons is not None:
            try:
                self.icons.decorate(self)
            except Exception:
                pass
        self._load_book()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<FocusIn>", self._on_focus_in)
        self._bind_keys()
        # エクスプローラーからファイルを落とす（画像は図に、ほかは開く。2026-12-06 班長決定。file_ops）
        self.file_drop = self._init_file_drop([self.panes, self.grid.body, self.canvas, self.sheet_list])
        if open_path:
            self.after(100, lambda: self.open_path(Path(open_path)))

    def _set_icon(self):
        icon = window_icon_path()
        if os.name == "nt" and icon.exists():
            try:
                self.iconbitmap(default=str(icon))
            except tk.TclError:
                pass

    # ======================================================================
    # ショートカットキー（Word・Excel と同じキー）
    # ======================================================================

    TK_EMACS_KEYS = ("<Control-Key-d>", "<Control-Key-h>", "<Control-Key-i>", "<Control-Key-k>", "<Control-Key-o>",
                     "<Control-Key-t>", "<Control-Key-space>", "<Control-Shift-Key-space>")

    def _bind_keys(self):
        for seq in self.TK_EMACS_KEYS:
            self.bind_class("Text", seq, "")
        mods = ("Control", "Command") if self.tk.call("tk", "windowingsystem") == "aqua" else ("Control",)

        def key(letter, command, on_text=True):
            # on_text が偽のキー（コピー・貼り付け・元に戻す）は、入力欄の中では、入力欄のもとの働きに任せる
            for mod in mods:
                for k in (letter, letter.upper()):
                    def handler(e, c=command, t=on_text):
                        if not t and self._focus_is_text():
                            return None
                        c()
                        return "break"
                    self.bind(f"<{mod}-Key-{k}>", handler)
        key("o", self.on_open)
        key("s", self.on_save)
        key("w", self.on_close_document)
        key("p", self.on_print)
        key("f", lambda: self.on_find(False))
        key("h", lambda: self.on_find(True))
        key("b", lambda: self.on_wrap("**"))
        key("i", self.on_indent)
        key("z", self.on_undo, on_text=False)
        key("y", self.on_redo, on_text=False)
        key("c", self.on_copy_cells, on_text=False)
        key("x", lambda: self.on_copy_cells(cut=True), on_text=False)
        key("v", self.on_paste_cells, on_text=False)
        key("d", lambda: self.on_fill("row"), on_text=False)
        key("r", lambda: self.on_fill("col"), on_text=False)     # Excel と同じ（右揃えのキーにしない。2026-12-13 班長指示）
        key("a", self.grid.select_all, on_text=False)
        for k in ("h", "H"):
            self.bind(f"<Control-Alt-Key-{k}>", lambda e: (self.on_highlight(), "break")[1])

    # ======================================================================
    # 部品
    # ======================================================================

    def _build(self):
        self._build_menu()
        self._build_ribbon()
        self.panes = panes = tk.PanedWindow(self, orient="horizontal", sashwidth=6, bd=0)
        panes.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._sheets_pane = ttk.Frame(panes)
        self._build_sheets(self._sheets_pane)
        self._preview_pane = ttk.Frame(panes)
        self._build_preview(self._preview_pane)
        self._work_pane = work = ttk.Frame(panes)
        panes.add(work, minsize=TABLE_MIN_WIDTH, stretch="always")
        if self.cfg.preview_visible:
            panes.add(self._preview_pane, before=work, width=self.cfg.preview_width or PREVIEW_DEFAULT_WIDTH,
                      minsize=200, stretch="never")
        if self.cfg.sheets_visible:
            panes.add(self._sheets_pane, before=self.panes.panes()[0], width=SHEETS_WIDTH, minsize=100,
                      stretch="never")
        self._build_name_row(work)
        self.status = ttk.Label(work, style="Note.TLabel", padding=(4, 4, 0, 0))
        self.status.pack(side="bottom", fill="x")
        self._build_dictionary_list(work)
        self._grid_frame = ttk.Frame(work, padding=(4, 0, 0, 0))
        self._grid_frame.pack(fill="both", expand=True)
        self.cell_info = ttk.Label(self._grid_frame, style="Note.TLabel", anchor="w", padding=(0, 0, 0, 4))
        self.cell_info.pack(fill="x")
        self.grid = Grid(self._grid_frame, self)
        self.grid.set_zoom(self.cfg.table_zoom / 100)
        self.grid.pack(fill="both", expand=True)
        self._build_cell_menu()

    def _build_menu(self):
        """メニューバーの「ファイル」と「ヘルプ」（標準 02「メニュー」）。ほかの操作はリボンに置く。"""
        bar = tk.Menu(self)
        f = tk.Menu(bar, tearoff=False)
        f.add_command(label="開く…", command=lambda: self.on_open(), accelerator="Ctrl+O")
        f.add_command(label="保存", command=lambda: self.on_save(), accelerator="Ctrl+S")
        f.add_command(label="閉じる", command=lambda: self.on_close_document(), accelerator="Ctrl+W")
        f.add_separator()
        f.add_command(label="オプション…", command=lambda: self.on_options())
        bar.add_cascade(label="ファイル", menu=f)
        h = tk.Menu(bar, tearoff=False)
        h.add_command(label="診断情報をコピー", command=self.on_copy_diagnostics)
        h.add_separator()
        h.add_command(label=f"{APP_NAME} について", command=self.on_about)
        bar.add_cascade(label="ヘルプ", menu=h)
        self.menus = {"ファイル": f, "ヘルプ": h}
        self.file_menu = f
        self.after_idle(lambda: self.configure(menu=bar))

    def _build_sheets(self, pane):
        """シートの一覧（VA Document のナビゲーションに当たる）。クリックでそのシートを出し、ダブルクリックで名前を変える。"""
        head = ttk.Frame(pane)
        head.pack(fill="x")
        ttk.Label(head, text="シート", padding=(0, 0, 0, 4)).pack(side="left")
        ttk.Button(head, text="追加", style="Small.TButton", command=self.on_add_sheet).pack(side="right", pady=(0, 4))
        frame = ttk.Frame(pane)
        frame.pack(fill="both", expand=True)
        self.sheet_list = ttk.Treeview(frame, show="tree", selectmode="browse", style=theme.LIST_STYLE)
        self.sheet_list.column("#0", width=SHEETS_WIDTH - 20)
        bar = ttk.Scrollbar(frame, orient="vertical", command=self.sheet_list.yview)
        self.sheet_list.configure(yscrollcommand=bar.set)
        self.sheet_list.pack(side="left", fill="both", expand=True)
        bar.pack(side="left", fill="y")
        self.sheet_list.bind("<<TreeviewSelect>>", self._on_sheet_select)
        self.sheet_list.bind("<Double-Button-1>", lambda e: self.on_rename_sheet())
        self.sheet_list.bind("<Button-3>", self._on_sheet_right)
        self.sheet_menu = m = tk.Menu(self, tearoff=False)
        m.add_command(label="シートを追加…", command=self.on_add_sheet)
        m.add_command(label="名前を変更…", command=self.on_rename_sheet)
        m.add_separator()
        m.add_command(label="上へ移動", command=lambda: self.on_move_sheet(-1))
        m.add_command(label="下へ移動", command=lambda: self.on_move_sheet(1))
        m.add_separator()
        m.add_command(label="削除", command=self.on_delete_sheet)

    def _on_sheet_select(self, event=None):
        sel = self.sheet_list.selection()
        if sel:
            self.show_sheet(int(sel[0]))

    def _on_sheet_right(self, event):
        row = self.sheet_list.identify_row(event.y)
        if row:
            self.show_sheet(int(row))
        self.sheet_menu.tk_popup(event.x_root, event.y_root)

    def _refresh_sheets(self):
        names = self.session.book.sheet_names()
        tree = self.sheet_list
        if [tree.item(i, "text") for i in tree.get_children()] != names:
            tree.delete(*tree.get_children())
            for i, name in enumerate(names):
                tree.insert("", "end", iid=str(i), text=name)
        if tree.selection() != (str(self.sheet_index),):
            tree.selection_set(str(self.sheet_index))
        tree.see(str(self.sheet_index))
        self.font_size_box.set(format_number(self.current_sheet.font_size))       # 字の大きさは、シートごと

    # ---------- 字の大きさ・表示の倍率 ----------

    def on_pages(self, attr, event=None):
        """［横］［縦］のページ数を、今のシートに当てる。"""
        s = self.current_sheet
        box = self.pages_wide_box if attr == "pages_wide" else self.pages_tall_box
        v = parse_number(box.get(), "ページ")
        if v is None or v != int(v) or not 1 <= v <= MAX_PAGES:
            box.set(str(getattr(s, attr)))
            if event is None or event.type != tk.EventType.FocusOut:
                messagebox.showinfo(APP_NAME, f"ページ数は、1〜{MAX_PAGES} の整数で入れてください。", parent=self)
            return "break"
        if int(v) != getattr(s, attr):
            self.grid.commit_edit()
            self.begin_change()
            self._fit_from = None       # ページ数を変えても、セルの字の入り方は変わらない
            setattr(s, attr, int(v))
            _, _, _, _, _, scale, across, down = page_plan(s, self.session.settings)
            self.changed(f"このシートは、横 {len(across)} × 縦 {len(down)} ページになります（大きさ {round(scale * 100)}%）。")
        box.set(str(int(v)))
        if event is not None and event.type != tk.EventType.FocusOut:
            self.grid.body.focus_set()
        return "break"

    def on_font_size(self, event=None):
        """［字の大きさ］：今のシートのセルの字の大きさ（ポイント）を変える（PDF にも効く）。"""
        s = self.current_sheet
        v = parse_number(self.font_size_box.get(), "pt")
        if v is not None:
            v = round(v * 2) / 2                    # 0.5 ポイントきざみ（Word・Excel と同じ）
        if v is None or not MIN_FONT_SIZE <= v <= MAX_FONT_SIZE:
            self.font_size_box.set(format_number(s.font_size))
            if event is None or event.type != tk.EventType.FocusOut:
                messagebox.showinfo(APP_NAME, f"字の大きさは、{format_number(MIN_FONT_SIZE)}〜{format_number(MAX_FONT_SIZE)} の数字"
                                    "（ポイント）で入れてください。", parent=self)
            return "break"
        if v != s.font_size:
            self.grid.commit_edit()
            self.begin_change()
            s.font_size = v
            self.changed(f"このシートの字の大きさを {format_number(v)} ポイントにしました。")
            self.grid._fit_ime(self.grid.body)
        self.font_size_box.set(format_number(v))
        if event is not None and event.type != tk.EventType.FocusOut:
            self.grid.body.focus_set()
        return "break"

    def show_marks(self):
        """表のセルの字を記号付きで出しているか（テーブルの上の［構文］。grid.Grid が使う）。"""
        own = self.__dict__
        return bool(own["marks_var"].get()) if "marks_var" in own else self.cfg.show_marks

    def on_toggle_marks(self):
        self.cfg.show_marks = bool(self.marks_var.get())
        config.save(self.cfg)
        self.grid.redraw()
        self.grid.body.focus_set()

    def on_zoom(self, event=None):
        self.set_zoom(int(self.zoom_box.get().rstrip("%")))
        self.grid.body.focus_set()

    def zoom_by(self, step):
        """倍率を、選べる値の1つ上（step=1）・1つ下（step=-1）にする（Ctrl＋ホイール）。"""
        choices = config.ZOOM_CHOICES
        k = choices.index(self.cfg.table_zoom) if self.cfg.table_zoom in choices else choices.index(100)
        self.set_zoom(choices[max(0, min(len(choices) - 1, k + step))])

    def set_zoom(self, percent):
        self.cfg.table_zoom = percent
        self.zoom_box.set(f"{percent}%")
        self.grid.set_zoom(percent / 100)
        self.status.configure(text=f"テーブルの倍率を {percent}% にしました（PDF には関係しません）。")

    def _build_name_row(self, work):
        """テーブルの上の段：構文ファイルの名前と［パスをコピー］、右端に表示の切り替え［構文］［書式付き］と［倍率］。"""
        self._name_row = row = ttk.Frame(work)
        row.pack(fill="x")
        # 右端から置き、名前が長いときに押し出されないようにする。表示の切り替えと倍率は、テーブルだけに効く操作なので、
        # テーブルの上に置く（2026-12-06 班長指示。それまではリボンの「表示」の組の［マークダウン］のチェックと「倍率」の欄）。
        # 表の表示の倍率（画面だけ。PDF には関係しない。2026-11-28 班長指示）
        self.zoom_box = ttk.Combobox(row, state="readonly", width=6, justify="right",
                                     values=[f"{z}%" for z in config.ZOOM_CHOICES])
        self.zoom_box.set(f"{self.cfg.table_zoom}%")
        self.zoom_box.bind("<<ComboboxSelected>>", self.on_zoom)
        self.zoom_box.pack(side="right", pady=(0, 4))
        self.zoom_label = ttk.Label(row, text="倍率", padding=(12, 0, 4, 4))
        self.zoom_label.pack(side="right")
        # ［構文］［書式付き］：［構文］は、表のセルの字を記号付き（記号は青い字）で出し、［書式付き］は、仕上がりの形（書式を
        # 当てた形）で出す。メモ帳の表示の切り替えにならう（2026-12-06 班長指示。それまでは［マークダウン］のチェック。名前は、
        # はじめ［記号］とし、2026-11-30 班長指示で［マークダウン］に改めていた）。この PC の設定に覚える（既定は［書式付き］）
        self.marks_var = tk.BooleanVar(value=self.cfg.show_marks)
        self.marks_switch = switch = ttk.Frame(row)
        switch.pack(side="right", pady=(0, 4))
        self.marks_buttons = {}
        for text, value in (("構文", True), ("書式付き", False)):
            b = ttk.Radiobutton(switch, text=text, value=value, variable=self.marks_var, style=theme.SEGMENT_STYLE,
                                command=self.on_toggle_marks, takefocus=False)
            b.pack(side="left")
            self.marks_buttons[text] = b
        self.doc_id_label = ttk.Label(row, style="Note.TLabel", anchor="w", padding=(4, 0, 0, 4))
        self.doc_id_label.pack(side="left")
        # 名前が入りきらないときは、後ろを「…」で省き、マウスを重ねると全体を出す（［パスをコピー］と右端の切り替え・倍率を
        # 押し出さないように。VA Document と同じ。2026-12-06）
        self._vatb_name_text = ""
        self._vatb_name_tip = tooltip.Tooltip(self.doc_id_label, "")
        row.bind("<Configure>", lambda e: self._fit_vatb_name(), add="+")
        self.copy_path_button = ttk.Button(row, text="パスをコピー", style="Small.TButton", command=self.on_copy_path)
        self.copy_path_button.pack(side="left", padx=(8, 0), pady=(0, 4))

    def _build_dictionary_list(self, work):
        """仮名リスト（表の下）。行のダブルクリックで、記号と元の語を変える・解除する（VA Document と同じ）。"""
        self._dictionary_frame = bottom = ttk.Frame(work, padding=(4, 6, 0, 0))
        bottom.pack(side="bottom", fill="x")
        title_row = ttk.Frame(bottom)
        title_row.pack(anchor="w")
        ttk.Label(title_row, text="仮名リスト").pack(side="left")
        ttk.Label(title_row, text="（ダブルクリックで編集）", style="Note.TLabel").pack(side="left")
        ttk.Button(title_row, text="ファイルから読み込む", style="Small.TButton", command=self.on_load_entries
                   ).pack(side="left", padx=(8, 0))
        tree_row = ttk.Frame(bottom)
        tree_row.pack(fill="x")
        self.tree = ttk.Treeview(tree_row, columns=("token", "word", "kind"), show="headings", height=4,
                                 selectmode="browse", style=theme.LIST_STYLE)
        for col, label, width in (("token", "仮名", 180), ("word", "元の語", 300), ("kind", "種別", 80)):
            self.tree.heading(col, text=label, anchor="w")
            self.tree.column(col, width=width, anchor="w", stretch=col == "word")
        ys = ttk.Scrollbar(tree_row, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="x", expand=True)
        ys.pack(side="left", fill="y")
        self.tree.bind("<Double-Button-1>", lambda e: self.on_edit_entry() if self.tree.identify_row(e.y) else None)

    def _build_cell_menu(self):
        """表の右クリックのメニュー。セル（None）・行の番号（"row"）・列の名前（"col"）の上で出すものを作る。違いは、
        見出しの繰り返し（2026-11-29 班長指示）の項目だけである。"""
        self.title_vars = {axis: tk.BooleanVar(self) for axis in ("row", "col")}
        self.cell_menus = {where: self._cell_menu(axes) for where, axes in
                           ((None, ("row", "col")), ("row", ("row",)), ("col", ("col",)))}

    def _cell_menu(self, title_axes):
        m = tk.Menu(self, tearoff=False)
        m.add_command(label="切り取り", command=lambda: self.on_copy_cells(cut=True), accelerator="Ctrl+X")
        m.add_command(label="コピー", command=self.on_copy_cells, accelerator="Ctrl+C")
        m.add_command(label="貼り付け", command=self.on_paste_cells, accelerator="Ctrl+V")
        m.add_separator()
        m.add_command(label="行を挿入", command=lambda: self.on_insert("row"))
        m.add_command(label="行を削除", command=lambda: self.on_delete_lines("row"))
        m.add_command(label="列を挿入", command=lambda: self.on_insert("col"))
        m.add_command(label="列を削除", command=lambda: self.on_delete_lines("col"))
        m.add_separator()
        m.add_command(label="図を挿入…", command=self.on_image)
        m.add_command(label="図を削除", command=self.on_delete_images)
        m.add_separator()
        for axis in title_axes:
            m.add_checkbutton(label=f"この{'行' if axis == 'row' else '列'}を各ページの見出しにする",
                              variable=self.title_vars[axis], command=lambda a=axis: self.on_title_lines(a))
        m.add_separator()
        m.add_command(label="選択範囲を仮名化…", command=self.on_register)
        m.add_command(label="選択範囲の仮名化を解除…", command=self.on_unregister_cells)
        return m

    def show_cell_menu(self, x, y, where=None):
        for axis, var in self.title_vars.items():
            var.set(self.is_title_lines(axis))
        menu = self.cell_menus[where]
        menu.entryconfigure("選択範囲を仮名化…", state="normal" if self.ai_shown() else "disabled")
        menu.entryconfigure("選択範囲の仮名化を解除…", state="normal" if self.selected_tokens() else "disabled")
        menu.entryconfigure("図を削除", state="normal" if self.selected_images() else "disabled")
        menu.tk_popup(x, y)

    def on_border_menu(self):
        b = self.border_button
        self.border_menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    # ======================================================================
    # 表の状態の知らせ（grid.Grid から呼ばれる）
    # ======================================================================

    def selection_changed(self):
        if self._refresh_job is not None:
            self.refresh(delay=True)        # セルを移っている間は、プレビューの作り直しを待つ（矢印キーが重くならないように）
        self._show_cell_info()
        self._draw_current_row(scroll=True)     # プレビューの現在行の帯（preview.py）
        g = self.grid
        if g.connector is not None and g.connector < len(self.current_sheet.connectors):
            self.line_kind.set(self.current_sheet.connectors[g.connector].kind)

    def editing_changed(self, editing):
        if not editing:             # 入力欄で変えた配置を取り消した（Esc）ときに、セルの配置に戻す
            self._show_alignment()

    def _show_alignment(self, text=None):
        """「書式」の左右・上下の配置の一覧に、今のセル（text があれば、その字）の配置を出す。今のセルが空なら、選んだ範囲
        （図の範囲も）の最初の、字か図のあるセルの配置を出す（行・列・表の全体を選んだとき、今のセルは空のことが多いため）。"""
        if text is None:
            s, g = self.current_sheet, self.grid
            text = s.text(*g.cursor)
            if not marks.split_lead(text).body:
                text = next((s.text(*k) for k in self.lead_cells() if marks.split_lead(s.text(*k)).body), text)
        align, valign = marks.alignment(text)
        for var, value in ((self.align_var, align), (self.valign_var, valign)):
            if var.get() != value:          # セルを移るたびに一覧のボタンを描き直さない
                var.set(value)

    def _show_cell_info(self):
        """表の上に、選んだセルの番地と字（記号入り）を出す。コネクタを選んでいれば、その線のこと。リボンの
        ［文字列を折り返す］と配置の一覧にも、今のセルの設定を出す（選んだとき・変えたとき・元に戻したとき）。"""
        g, s = self.grid, self.current_sheet
        self.wrap_var.set(g.cursor in s.wrap)
        if g.editor is None:
            self._show_alignment()
        if g.connector is not None and g.connector < len(s.connectors):
            k = s.connectors[g.connector]
            text = (f"線：{range_address(*k.start)} から {range_address(*k.end)} へ（{k.direction}・"
                    f"{'中央から' if k.from_center else '外周から'}・{'手前で曲げる' if k.corner_before_end else '真ん中で曲げる'}・"
                    f"{k.kind}{'・中央に×' if k.cross else ''}）。Delete で削除、［線の種類］で種類を変えられます。")
        else:
            label = ranges_label(g.ranges(), g.cursor)
            raw = s.text(*g.cursor).replace("\n", "↵")
            text = f"{label}　{raw[:80]}"
        self.cell_info.configure(text=text)
        self._sync_size_boxes()

    def _sync_size_boxes(self):
        """［列の幅］［行の高さ］の欄に、選んでいる列・行（Ctrl で足した範囲も）の値を出す（そろっていなければ空。Excel と同じ）。"""
        s = self.current_sheet
        self.pages_wide_box.set(str(s.pages_wide))
        self.pages_tall_box.set(str(s.pages_tall))
        for axis, box, sizes in (("col", self.col_width_box, s.col_widths), ("row", self.row_height_box, s.row_heights)):
            values = {sizes[k] for k in self.selected_lines(axis) if k < len(sizes)}
            box.delete(0, "end")
            if len(values) == 1:
                box.insert(0, format_number(values.pop()))

    def on_toggle_sheets(self):
        show = bool(self.sheets_var.get())
        self.cfg.sheets_visible = show
        config.save(self.cfg)
        panes = [str(p) for p in self.panes.panes()]
        if show and str(self._sheets_pane) not in panes:
            self.panes.add(self._sheets_pane, before=self.panes.panes()[0], width=SHEETS_WIDTH, minsize=100,
                           stretch="never")
        elif not show and str(self._sheets_pane) in panes:
            self.panes.forget(self._sheets_pane)

    # ======================================================================
    # 文書
    # ======================================================================

    def _load_book(self):
        """セッションの表を画面に出す（開いた・閉じたとき）。"""
        self.sheet_index = 0
        self.clear_history()
        self._changed_cells = []
        self._ai_forced = False
        self.grid.set_sheet(self.current_sheet)
        self._sync_settings_boxes()
        self._refresh_dictionary()
        self._refresh_sheets()
        self._update_title()
        self._show_cell_info()
        self.refresh()
        self.grid.body.focus_set()

    def is_blank(self):
        """白紙のまま変えていない新しい文書か（［閉じる］・［印刷］を押せない。標準 02「メニュー」）。"""
        return self.session.is_blank()

    def title_text(self):
        s = self.session
        name = s.pdf_path.name if s.pdf_path else NEW_NAME
        return f"{'＊' if s.is_modified() else ''}{name} - {APP_NAME}"

    def _update_title(self):
        self.title(self.title_text())
        s = self.session
        state = "disabled" if self.is_blank() else "normal"
        self.close_button.configure(state=state)
        self.file_menu.entryconfigure("閉じる", state=state)
        self.print_button.configure(state=state if printing.available() else "disabled")
        none = "（開かれていません）" if self.session.book.is_empty() else "（保存していません）"
        self.pdf_name_label.configure(text=f"プレビュー：{s.pdf_path.name}" if s.pdf_path and s.version else f"プレビュー：{none}")
        self._vatb_name_text = f"テーブル：{s.vatb_path.name}" if s.version else f"テーブル：{none}"
        self._fit_vatb_name()
        self.copy_path_button.configure(state="normal" if s.version else "disabled")

    def _fit_vatb_name(self):
        """構文ファイルの名前を、テーブルの上の段に入る分だけ出す（入りきらなければ後ろを「…」で省き、マウスを重ねると全体を
        出す）。段の幅がまだ決まっていないときは、省かない。"""
        own = self.__dict__
        if "zoom_box" not in own or "copy_path_button" not in own:
            return
        room = (self._name_row.winfo_width() - self.copy_path_button.winfo_reqwidth() - self.marks_switch.winfo_reqwidth()
                - self.zoom_label.winfo_reqwidth() - self.zoom_box.winfo_reqwidth() - 24)
        text = shown = self._vatb_name_text
        if room > 1:
            font = tkfont.nametofont(ttk.Style(self).lookup("Note.TLabel", "font") or "TkDefaultFont")
            if font.measure(text) > room:
                while shown and font.measure(shown + "…") > room:
                    shown = shown[:-1]
                shown += "…"
        if str(self.doc_id_label.cget("text")) != shown:
            self.doc_id_label.configure(text=shown)
        self._vatb_name_tip.text = text if shown != text else ""

    def on_settings_changed(self, event=None):
        labels = {d.label: d.key for d in DOC_TYPES.values()}
        pages = {v: k for k, v in PAGE_NUMBER_LABELS.items()}
        orients = {v: k for k, v in ORIENTATION_LABELS.items()}
        self.session.settings = vatb.Settings(labels[self.doc_type_box.get()], pages[self.page_number_box.get()],
                                              orients[self.orientation_box.get()])
        self.cfg.remember_settings(self.session.settings)
        config.save(self.cfg)
        self._update_title()
        self.grid.redraw()
        self.refresh()
        self.grid.body.focus_set()

    def _sync_settings_boxes(self):
        s = self.session.settings
        self.doc_type_box.set(DOC_TYPES[s.doc_type].label)
        self.page_number_box.set(PAGE_NUMBER_LABELS[s.page_number])
        self.orientation_box.set(ORIENTATION_LABELS[s.orientation])

    def on_find(self, replace):
        self.grid.commit_edit()
        if self._find_dialog is None:
            self._find_dialog = FindDialog(self, replace)
        else:
            self._find_dialog.set_mode(replace)
            self._find_dialog.lift()

    def on_options(self):
        dlg = OptionsDialog(self, self.cfg, self.session.prompt or vatb.PROMPT, vatb.PROMPT,
                            theme.editor_font_choices(self), config.FONT_SIZE_RANGE, config.NAV_LINE_SPACING_RANGE)
        r = dlg.result
        if r is None:
            return
        old_folder = Path(self.cfg.vatb_folder)
        if Path(r["vatb_folder"]).resolve() != old_folder.resolve():
            current = old_folder / vatb.file_name(self.session.doc_id)
            if self.session.vatb_file is None and current.exists():
                self.session.vatb_file = current        # 今の文書は、これまでの場所の構文ファイルを使い続ける
            self.cfg.vatb_folder = r["vatb_folder"]
        if r["prompt"] is not None:
            custom = None if vatb.is_default_prompt(r["prompt"]) else r["prompt"]
            self.session.prompt = custom
            self.cfg.ai_prompt = custom or ""
            self.cfg.ai_prompt_base = vatb.PROMPT_SHA256 if custom else ""
            self.session.rewrite_prompt()
        self.cfg.list_font_family = r["list_font_family"]
        self.cfg.list_font_size = r["list_font_size"]
        self.cfg.list_line_spacing_pt = r["list_line_spacing"]
        theme.apply_nav_prefs(self, self.cfg.list_font_family, self.cfg.list_font_size, self.cfg.list_line_spacing_pt)
        config.save(self.cfg)
        self.status.configure(text="オプションを変えました。")

    # ---------- ウィンドウ ----------

    def _restore_window(self):
        cfg = self.cfg
        if cfg.window_geometry and _on_screen(cfg.window_geometry):
            self.geometry(cfg.window_geometry)
            self._normal_geometry = cfg.window_geometry
        if cfg.window_zoomed:
            try:
                self.state("zoomed")
            except tk.TclError:
                pass
        self.bind("<Configure>", self._on_window_configure, add="+")

    def _on_window_configure(self, event=None):
        if event is not None and event.widget is self and self.state() == "normal":
            self._normal_geometry = self.geometry()

    def on_close(self):
        self.grid.commit_edit()
        if not self._confirm_discard():
            return
        cfg = self.cfg
        try:
            zoomed = self.state() == "zoomed"
            cfg.window_zoomed = zoomed
            cfg.window_geometry = self._normal_geometry if zoomed and self._normal_geometry else self.geometry()
            self._remember_preview_width()
        except tk.TclError:
            pass
        cfg.remember_settings(self.session.settings)
        try:
            config.save(cfg)
        except OSError as e:
            self.errors.record(e, "設定の保存")
        if self._preview_doc is not None:
            self._preview_doc.close()
        self.destroy()


def main():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # 高 DPI で字がぼやけないように
        except Exception:
            pass
        if not getattr(sys, "frozen", False):
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
            except Exception:
                pass
    path = sys.argv[1] if len(sys.argv) > 1 else None
    try:
        window = MainWindow(open_path=path)
    except Exception as e:
        diagnostics.ErrorLog().record(e, "起動")
        raise
    window.mainloop()
