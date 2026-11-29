"""検索と置換（リボンの「編集」の［検索］［置換］。Ctrl+F・Ctrl+H）。

・すべてのシートのセル（記号入りの字。画面に出ている字）を、今のセルの次から、行・列の順に探す。見つけたセルを選ぶ。
・探す字に仮名化した語（実名）があれば、記号に置き換えてから探す（セルは常に記号なので、実名でも見つかるように。
  VA Document の検索と同じ。2026-11-30 班長指示）。貼り付けた字の空白・改行と目に見えない字は除く（search_word）。
・置換は、見つけたセルの字の中の、探す字をすべて置き換える。［すべて置換］は、すべてのシートで置き換える（Ctrl+Z 1回で戻せる）。
・閉じずに表の操作を続けられる画面にする（Word の検索と同じ）。
"""
import tkinter as tk
import unicodedata
from tkinter import ttk

from . import theme

_EDGE = "  \t\r\n"     # 前後から除く字（半角空白・ノーブレークスペース・タブ・改行）


def search_word(text):
    """検索する文字列を整える（VA Document Ver430 の search_word と同じ。2026-11-30 班長指示「VA Document に揃える」）。

    PDF やチャットの画面から写した名前を貼ると、後ろに区切りの空白・改行が付いたり、目に見えない字（ゼロ幅スペース・
    BOM・方向の印など。Unicode の書式文字 Cf）が混じったりして、仮名化した語でも見つからなかった（同日 班長指摘
    「貼り付けだと見つからない」）。そこで、目に見えない字を除き、前後の半角空白・タブ・改行を除き、後ろの全角空白を除く。
    前の全角空白は残す（VA Document で「　原告」で字下げの段落を探す・置き換えるため。揃える）。除くと何も残らないとき
    （全角空白だけを探すなど）は、除かずに探す。置換後の文字列は整えない。"""
    word = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    word = word.strip(_EDGE).rstrip(_EDGE + "　")
    return word or text


class FindDialog(tk.Toplevel):
    def __init__(self, app, replace=False):
        super().__init__(app)
        self.app = app
        self.title("検索と置換")
        self.transient(app)
        self.resizable(False, False)
        self.configure(background=theme.WINDOW_BG)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        body = ttk.Frame(self, padding=(14, 12, 14, 12))
        body.pack(fill="both")
        self.find = tk.StringVar()
        self.repl = tk.StringVar()
        ttk.Label(body, text="検索する文字列").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=2)
        self.find_box = ttk.Entry(body, textvariable=self.find, width=36)
        self.find_box.grid(row=0, column=1, sticky="we", pady=2)
        self.repl_label = ttk.Label(body, text="置換後の文字列")
        self.repl_box = ttk.Entry(body, textvariable=self.repl, width=36)
        self.repl_label.grid(row=1, column=0, sticky="w", padx=(0, 8), pady=2)
        self.repl_box.grid(row=1, column=1, sticky="we", pady=2)
        bar = ttk.Frame(body)
        bar.grid(row=0, column=2, rowspan=4, sticky="n", padx=(10, 0))
        ttk.Button(bar, text="次を検索", style="Accent.TButton", command=self.find_next).pack(fill="x")
        self.replace_button = ttk.Button(bar, text="置換", command=self.replace_one)
        self.replace_button.pack(fill="x", pady=(4, 0))
        self.replace_all_button = ttk.Button(bar, text="すべて置換", command=self.replace_all)
        self.replace_all_button.pack(fill="x", pady=(4, 0))
        ttk.Button(bar, text="閉じる", command=self.close).pack(fill="x", pady=(4, 0))
        self.note = ttk.Label(body, text="", style="Note.TLabel")
        self.note.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.bind("<Return>", lambda e: self.find_next())
        self.set_mode(replace)
        self.update_idletasks()
        x = app.winfo_rootx() + app.winfo_width() - self.winfo_reqwidth() - 40
        y = app.winfo_rooty() + 120
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def set_mode(self, replace):
        state = "normal" if replace else "disabled"
        for w in (self.repl_box, self.replace_button, self.replace_all_button):
            w.configure(state=state)
        self.find_box.focus_set()
        self.find_box.select_range(0, "end")

    def close(self):
        self.app._find_dialog = None
        self.destroy()

    def _places(self):
        """探す順のセルの並び [(シートの番号, 行, 列)]（今のシートの今のセルの次から、ひと回り）。絞り込みで隠れた行は、
        探さない（Excel と同じ）。"""
        book = self.app.session.book
        order = [(i, r, c) for i, s in enumerate(book.sheets) for (r, c) in sorted(s.cells) if r not in s.hidden]
        here = (self.app.sheet_index, *self.app.grid.cursor)
        after = [p for p in order if p > here]
        return after + [p for p in order if p <= here]

    def _word(self):
        """探す字（貼り付けた字を整え〔search_word〕、仮名化した語は記号にする）。"""
        return self.app.session.dictionary.pseudonymize(search_word(self.find.get()))

    def find_next(self):
        word = self._word()
        if not word:
            return False
        book = self.app.session.book
        for i, r, c in self._places():
            if word in book.sheets[i].text(r, c):
                self.app.show_cell(i, r, c)
                self.note.configure(text="")
                return True
        self.note.configure(text="見つかりませんでした。")
        return False

    def replace_one(self):
        word, new = self._word(), self.repl.get()
        if not word:
            return
        s = self.app.current_sheet
        r, c = self.app.grid.cursor
        text = s.text(r, c)
        if word in text:
            self.app.set_cell_text(r, c, text.replace(word, new))
        self.find_next()

    def replace_all(self):
        word, new = self._word(), self.repl.get()
        if not word:
            return
        n = self.app.replace_all(word, new)
        self.note.configure(text=f"{n} か所を置き換えました。" if n else "見つかりませんでした。")
