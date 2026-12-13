"""メインの画面のリボン（app.MainWindow の部品。mixin）。組ごとに1つの処理にする。"""
import tkinter as tk
from tkinter import ttk

from . import marks, theme
from .sheet_lines import BORDER_COMMANDS, DOWN, LINE_KINDS, RIGHT, THIN
from .doctypes import DOC_TYPES, ORIENTATION_LABELS, PAGE_NUMBER_LABELS
from .ribbon import Ribbon, labeled_rows

PAGE_CHOICES = [str(n) for n in range(1, 11)]   # ［横］［縦］のページ数の一覧（大きい数は打つ）
# ［字の大きさ］の選択欄に並べる値（ポイント。ほかの値も入れられる）
FONT_SIZE_CHOICES = ("6", "7", "8", "9", "10", "10.5", "11", "12", "14", "16")


class RibbonMixin:
    AI_BOX_PACK = {"side": "right", "anchor": "n", "pady": (0, 4)}
    def _build_ribbon(self):
        """リボン（VA Document と同じ形）。組の順は、ファイル・レイアウト・書式・セル・コネクタ・編集・表示。
        「AI 連携」の組は、白い地を枠で囲んでウィンドウの右上に置く。「書式」の［見出し］［箇条書き］［段落番号］と「挿入」の組は
        置かない（2026-11-28 班長指示）。2026-12-06 に足した［図］は「セル」の組に置く（同日 班長指示。はじめは「挿入」の組を
        作って［図］だけを置いたが、班長の指示で組を除き、「セル」の組に移した）。"""
        top = ttk.Frame(self)
        top.pack(fill="x", padx=8, pady=(8, 0))
        self._ai_box = box = ttk.Frame(top, style="Border.TFrame", padding=1)
        box.pack(**self.AI_BOX_PACK)
        self.ai_ribbon = Ribbon(box, self.icons, boxed=True)
        self.ai_ribbon.pack()
        self.ribbon = rb = Ribbon(top, self.icons)
        rb.pack(side="left", fill="x", expand=True, anchor="n", pady=(0, 4))
        self._ribbon_file(rb)
        self._ribbon_layout(rb)
        self._ribbon_format(rb)
        self._ribbon_cell(rb)
        self._ribbon_connector(rb)
        self._ribbon_view(rb)
        self._ribbon_ai()
        self.ai_ribbon.bind("<Configure>", lambda e: self._align_ribbon_heights(), add="+")
        rb.bind("<Configure>", lambda e: self.after_idle(self._align_ribbon_heights), add="+")

    def _ribbon_file(self, rb):
        """リボンの「ファイル」。"""
        g = rb.group("ファイル")
        g.small("開く", self.on_open, grow=True)
        g.small("保存", self.on_save, grow=True)
        self.close_button = g.small("閉じる", self.on_close_document)

    def _ribbon_layout(self, rb):
        """リボンの「レイアウト」。"""
        # レイアウト：文書の種類（余白と表題の配置）・ページ番号・向き（2026-11-28 班長指示）
        g = rb.group("レイアウト")
        frame, (self.doc_type_box, self.page_number_box, self.orientation_box) = labeled_rows(g.body, [
            ("文書の種類", lambda m: ttk.Combobox(m, state="readonly", width=16,
                                                values=[d.label for d in DOC_TYPES.values()])),
            ("ページ番号", lambda m: ttk.Combobox(m, state="readonly", width=16,
                                                values=list(PAGE_NUMBER_LABELS.values()))),
            ("向き", lambda m: ttk.Combobox(m, state="readonly", width=16, values=list(ORIENTATION_LABELS.values())))])
        g.block(frame)
        self._fit_rows(frame)
        for box_ in (self.doc_type_box, self.page_number_box, self.orientation_box):
            box_.bind("<<ComboboxSelected>>", self.on_settings_changed)
        # ページ数：今のシートを、横・縦それぞれ何ページまでに収めるか（Excel の「次のページ数に合わせて印刷」と同じ。
        # シートごと。2026-11-29 班長指示）
        frame, (self.pages_wide_box, self.pages_tall_box) = labeled_rows(g.body, [
            ("横", lambda m: ttk.Combobox(m, width=3, values=PAGE_CHOICES, justify="right")),
            ("縦", lambda m: ttk.Combobox(m, width=3, values=PAGE_CHOICES, justify="right"))])
        for row in range(2):
            ttk.Label(frame, text="ページ", style="Ribbon.TLabel").grid(row=row, column=2, sticky="w", padx=(4, 2))
        g.block(frame)
        self._fit_rows(frame)
        for attr, box in (("pages_wide", self.pages_wide_box), ("pages_tall", self.pages_tall_box)):
            for seq in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
                box.bind(seq, lambda e, a=attr: self.on_pages(a, e))

    def _ribbon_format(self, rb):
        """リボンの「書式」。"""
        # 書式：［太字］［傍点］［均等割付］、［インデント］と左右・上下の配置の一覧、［表題］［ヘッダー］［フッター］。配置は、
        # ［左］［中央］［右］と［上］［中央］［下］を、それぞれ1つのドロップダウンリストにまとめる（2026-12-13 班長指示「コマンドボタンが
        # 増えるので」。それまでは［中央］［右］のボタン）。一覧には今のセルの配置を出す。既定は左・上。表のセルではなく
        # シートごとの字（表題・ヘッダー・フッター）を、1つの列にまとめる（2026-11-29 班長指示「表題とインデントの位置を
        # 入れ替える」）
        g = rb.group("書式")
        g.small("太字", lambda: self.on_wrap("**"))
        g.small("傍点", lambda: self.on_wrap("*"))
        g.small("均等割付", self.on_distribute)
        g.small("インデント", self.on_indent)
        self.align_var, self.valign_var = tk.StringVar(value=marks.LEFT), tk.StringVar(value=marks.TOP)
        self.align_button = self._icon_list(g.body, self.align_var, self.ALIGNS, "左右の配置", 4,
                                            lambda: self.on_align(self.align_var.get()))
        self.valign_button = self._icon_list(g.body, self.valign_var, self.VALIGNS, "上下の配置", 4,
                                             lambda: self.on_align(self.valign_var.get(), "valign"))
        g.stack(self.align_button)
        g.stack(self.valign_button)
        g.small("表題", self.on_title)
        g.small("ヘッダー", lambda: self.on_area("header"))
        g.small("フッター", lambda: self.on_area("footer"))

    def _ribbon_cell(self, rb):
        """リボンの「セル（列の幅・行の高さ・字の大きさ・罫線・折り返し・図）」。"""
        # セル：列の幅・行の高さ（mm）、字の大きさ（ポイント。シートごと）。どれも欄をいつも出し、選んでいる列・行・シートの
        # 値を見せる（2026-11-28 班長指示。それまでは、列の幅・行の高さはボタンで、押すと画面を開いた）
        g = rb.group("セル")
        ttk.Style(self).configure("Ribbon.TEntry", padding=2)      # 下の［字の大きさ］の選択欄と同じ高さにする
        frame, (self.col_width_box, self.row_height_box, self.font_size_box) = labeled_rows(g.body, [
            ("列の幅", lambda m: ttk.Entry(m, width=6, style="Ribbon.TEntry", justify="right")),
            ("行の高さ", lambda m: ttk.Entry(m, width=6, style="Ribbon.TEntry", justify="right")),
            ("字の大きさ", lambda m: ttk.Combobox(m, width=4, values=FONT_SIZE_CHOICES, justify="right"))])
        for row, unit in enumerate(("mm", "mm", "pt")):
            ttk.Label(frame, text=unit, style="Ribbon.TLabel").grid(row=row, column=2, sticky="w", padx=(4, 2))
        for axis, box in (("col", self.col_width_box), ("row", self.row_height_box)):
            box.bind("<Return>", lambda e, a=axis: self.on_size_box(a))
            box.bind("<KP_Enter>", lambda e, a=axis: self.on_size_box(a))
            box.bind("<Escape>", lambda e: (self._sync_size_boxes(), self.grid.body.focus_set(), "break")[2])
            box.bind("<FocusOut>", lambda e: self._sync_size_boxes())      # Enter を押さずに離れたら、今の値に戻す
        for seq in ("<<ComboboxSelected>>", "<Return>", "<FocusOut>"):
            self.font_size_box.bind(seq, self.on_font_size)
        # ［罫線］：Excel の［罫線］のメニューと同じ項目・並び・アイコン。線の種類は項目で決まる（2026-11-28 班長指示。それまでは
        # 「罫線」の組に置き、コネクタと共通の［線の種類］で決めていた）。［列の幅］の欄と同じ行に置き、上下の位置をそろえる
        # （リボンの小さいボタンの列に置くと、3行の欄の並びと行の高さが合わず、ずれた。同日 班長指摘）。アイコンは格子
        self.border_button = ttk.Button(frame, text="罫線", command=self.on_border_menu, style="Ribbon.TButton",
                                        takefocus=False, **g._images("罫線", None, False))
        self.border_button.grid(row=0, column=3, sticky="w", padx=(8, 0))
        # ［文字列を折り返す］：選んだセルの字を、セルの幅で折り返す（Excel と同じ名前・働き。外すと、1行のまま、字のない隣の
        # セルへはみ出す）。チェックは今のセルの設定を出し、押すと選んだセルのすべてに当てる（2026-11-28 班長指示）
        self.wrap_var = tk.BooleanVar(value=False)
        self.wrap_check = tk.Checkbutton(frame, text="文字列を折り返す", variable=self.wrap_var, command=self.on_text_wrap,
                                         background=theme.WINDOW_BG, padx=self._under_icon())
        self.wrap_check.grid(row=1, column=3, sticky="w", padx=(8, 0))
        # ［図］：画像のファイルを選び、選んだ範囲に置く。［字の大きさ］の欄と同じ行に置く（2026-12-06 班長指示「挿入グループを
        # 削除し、セルグループに追加する」）
        self.image_button = ttk.Button(frame, text="図", command=self.on_image, style="Ribbon.TButton",
                                       takefocus=False, **g._images("図", None, False))
        self.image_button.grid(row=2, column=3, sticky="w", padx=(8, 0))
        g.block(frame)
        self._fit_rows(frame)
        self.border_menu = tk.Menu(self, tearoff=False)
        self._menu_images = []
        for command in BORDER_COMMANDS:
            if command is None:
                self.border_menu.add_separator()
                continue
            label, key, _, _, icon = command
            image = self._icon(icon)
            self.border_menu.add_command(label=f"{label}({key})", underline=len(label) + 1,
                                         command=lambda c=label: self.on_border(c),
                                         **({"image": image, "compound": "left"} if image else {}))

    def _ribbon_connector(self, rb):
        """リボンの「コネクタ」。"""
        # コネクタ（家系図の線）：左の列に上から［線の種類］［右へ引く］［下へ引く］、右の列に［中央から］［手前で曲げる］
        # （2026-11-28 班長指示。それまでは「線を引く」の組で、線の種類は罫線と共通だった。同日、［右へ引く］［下へ引く］を
        # 右の列から［線の種類］の下に移した）。VAコネクトと同じく、始点のセルを選び、Ctrl を押しながら終点のセルを選んで、
        # ［右へ引く］［下へ引く］を押す。どれも小さいボタンと同じ列・行に積み、上下の位置をそろえる。
        # 亡くなった人の箱の×と斜線は、この組ではなく、［罫線］のメニューで引く（2026-12-05 班長指示）。右の列の［手前で曲げる］の
        # 下の［×を付ける］（チェック）は、引く線の中央に×を付けるかを決める（離婚した夫婦の線の印。同日 班長指示。はじめは、
        # 選んだ線に×を付けるボタンにしたが、線を引くときに選べるチェックボックスに改めた）。線を引くたびに外す（同日 班長指示。
        # line_ops.on_connect）
        g = rb.group("コネクタ")
        self.line_kind = tk.StringVar(value=THIN)
        self.line_kind_button = self._icon_list(
            g.body, self.line_kind, [(kind, kind, self.LINE_ICONS[kind]) for kind in LINE_KINDS], "線の種類", 7,
            self.on_line_kind)
        g.stack(self.line_kind_button)
        g.small("右へ引く", lambda: self.on_connect(RIGHT))
        g.small("下へ引く", lambda: self.on_connect(DOWN))
        self.from_center_var = tk.BooleanVar(value=False)
        g.stack(tk.Checkbutton(g.body, text="中央から", variable=self.from_center_var))
        self.corner_var = tk.BooleanVar(value=True)
        g.stack(tk.Checkbutton(g.body, text="手前で曲げる", variable=self.corner_var))
        self.cross_var = tk.BooleanVar(value=False)
        g.stack(tk.Checkbutton(g.body, text="×を付ける", variable=self.cross_var))

    def _ribbon_view(self, rb):
        """リボンの「編集と表示」。"""
        # 編集・表示
        g = rb.group("編集")
        g.small("検索", lambda: self.on_find(False))
        g.small("置換", lambda: self.on_find(True))
        g = rb.group("表示")
        self.ai_var = tk.BooleanVar(value=self.cfg.ai_visible)
        self.ai_check = tk.Checkbutton(g.body, text="AI 連携", variable=self.ai_var, command=self.on_toggle_ai)
        g.stack(self.ai_check)
        self.preview_var = tk.BooleanVar(value=self.cfg.preview_visible)
        g.stack(tk.Checkbutton(g.body, text="プレビュー", variable=self.preview_var, command=self.on_toggle_preview))
        self.sheets_var = tk.BooleanVar(value=self.cfg.sheets_visible)
        g.stack(tk.Checkbutton(g.body, text="シート", variable=self.sheets_var, command=self.on_toggle_sheets))
        # 「倍率」の欄と［マークダウン］のチェックは、2026-12-06 班長指示で、テーブルの上の段（［パスをコピー］の段）に移した
        # （app._build_name_row。［マークダウン］は［構文］［書式付き］の切り替えにした）
        # ［蛍光ペン］は、この組の一番下に置く（2026-11-29 班長指示）
        self.highlight_button = g.small("蛍光ペン", self.on_highlight)

    def _ribbon_ai(self):
        """リボンの「AI 連携」。"""
        g = self.ai_ribbon.group("AI 連携")
        self.register_button = g.large("選択範囲を\n仮名化", self.on_register)
        g.small("コピー", self.on_copy_vatb)
        g.small("貼り付け", self.on_import)

    def _under_icon(self, pixels=7):
        """ボタンと同じ列に置くチェックボックスなどの左の余白（画素）。ボタンは内側の余白の分だけアイコンが右に寄るので、
        そのままでは□と字が左にはみ出す。□がアイコンの真下に、字がボタンの字の下に来るようにする（2026-11-29 班長指摘
        「整列できていない」）。アイコンを出せないときは、余白を足さない。"""
        return round(pixels * self.icons.scale) if self.icons else 1

    def _fit_rows(self, frame):
        """欄の並び（labeled_rows）の行の高さを、リボンの小さいボタンの高さにそろえる（欄はボタンより少し高く、隣の組の
        ボタンと上下がずれた。2026-11-28 班長指摘）。欄の上下の余白を取り、行の高さをボタンの高さにする（欄の並びの上の端は、
        ribbon.RibbonGroup._place で、ボタンの列とそろえる）。"""
        row_h = self.close_button.winfo_reqheight()
        for w in frame.grid_slaves():
            w.grid_configure(pady=0)
        for r in range(frame.grid_size()[1]):
            frame.rowconfigure(r, minsize=row_h)

    # 線の種類 → 見本のアイコン（drawn_icons.py）
    LINE_ICONS = {"細線": "line_thin", "点線": "line_dotted", "太線": "line_thick", "二重線": "line_double"}
    # 配置の一覧：(名前, セルの字の先頭の記号, アイコン)。既定の左・上の記号は、字には書かない（marks.join_lead）。メニューの値を空にすると、Tk が
    # 項目の名前を値にするので、空にしない
    ALIGNS = (("左", marks.LEFT, "text_align_left"), ("中央", marks.CENTER, "text_align_center"),
              ("右", marks.RIGHT, "text_align_right"))
    VALIGNS = (("上", marks.TOP, "valign_top"), ("中央", marks.MIDDLE, "valign_middle"), ("下", marks.BOTTOM, "valign_bottom"))

    def _icon(self, name, disabled=False):
        """アイコンの画像（作れなければ None。字だけで使える）。"""
        if self.icons is None:
            return None
        try:
            return self.icons.image(name, disabled=disabled)
        except Exception:
            return None

    def _icon_list(self, parent, variable, choices, tip, width, command):
        """項目ごとにアイコンの付いたドロップダウンリスト（コネクタの［線の種類］と、配置）。choices は (名前, variable の値,
        アイコン) の並び、tip は説明文の名前（tooltip.TIPS）。ttk の選択欄は、一覧に絵を出せないので、メニューを開くボタンにする
        （2026-11-28 班長指示）。選んでいる項目のアイコンと名前を、ボタンに出す。"""
        button = ttk.Menubutton(parent, style="IconList.TMenubutton", width=width)
        button.tip_key = tip
        menu = tk.Menu(button, tearoff=False)

        def picture(icon):
            image = self._icon(icon)
            return {"image": image, "compound": "left"} if image else {}
        for label, value, icon in choices:
            menu.add_radiobutton(label=label, value=value, variable=variable, command=command, **picture(icon))
        button.configure(menu=menu)

        def show(*_):
            label, _, icon = next((c for c in choices if c[1] == variable.get()), choices[0])
            button.configure(text=label, **picture(icon))
        variable.trace_add("write", show)
        show()
        return button

    def _align_ribbon_heights(self):
        frame = 4
        main = max((g.winfo_reqheight() for g in self.ribbon.groups), default=0)
        ai = max((g.winfo_reqheight() for g in self.ai_ribbon.groups), default=0)
        height = max(main, ai + frame) if self._ai_box.winfo_manager() else main
        if height != self.ribbon._min_height:
            self.ribbon.set_min_height(height)
            self.ai_ribbon.set_min_height(height - frame)
