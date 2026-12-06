"""表（ブック・シート・セル・罫線・コネクタ）のデータと、その操作。画面からは独立させる。

・1つの文書（ブック）は、1つ以上のシートを持つ。1つのシートが1つの表で、PDF では指定のページ数（はじめは1ページ）になる。
・セルの字は、画面に出すときと同じく、仮名化した語を記号（〔人名Ａ〕など）に置き換えた形で持つ（VA Document の
  エディターと同じ。実名は、PDF に組むときに記号を元の語に戻して作る。session.py）。
・セルの字には、VA Document と同じ記号を書ける（行頭の :-: 中央・--: 右・->2 インデント、
  **太字**・*傍点*・==蛍光ペン==・[語]{5} 均等割付。marks.py）。
・罫線は、セルの辺ごとに持つ。横の罫線 hlines[(r, c)] は r 行目の上の辺（r が行の数なら、最後の行の下の辺）の c 列目の分、
  縦の罫線 vlines[(r, c)] は c 列目の左の辺（c が列の数なら、最後の列の右の辺）の r 行目の分。隣り合うセルで辺を
  共有するので、片方のセルの右と、隣のセルの左が食い違うことがない。
・コネクタ（家系図の線）は、始点と終点のセルの範囲で持つ（VAコネクトと同じ考え方。列の幅や行の高さを変えても、セルに付いて動く）。
・斜線（右下がり・右上がり。両方そろえば×。家系図で亡くなった人の箱に引く）は、範囲と向きで持ち、範囲の全体の対角に引く
  （Excel の斜線の罫線は1つのセルか結合したセルに引くが、VA Table にはセルの結合がなく、箱が2つ以上のセルにまたがることが
  あるため。2026-12-05 班長決定）。
・図（写真など）も、斜線と同じく範囲と番号で持ち、範囲の全体に、縦横の比を保って収まるいちばん大きい大きさで、中央に置く
  （Excel 365 の［セルに配置］と同じ考え。2026-12-06 班長指示。検討_図の挿入.md）。図のデータは、ここには持たない
  （session.Session.images。番号で結ぶ）。
・長さは mm で持つ（利用者が変えたくなる初めの値は、下の定数の1か所に集める）。行・列の番号は 0 から数える。
"""
import copy
import re
from dataclasses import dataclass, field

MM = 72 / 25.4                  # 1mm のポイント数

# 利用者が変えたくなる値（新しいシートの大きさ）
DEFAULT_COL_MM = 20.0           # 列の幅（mm）
DEFAULT_ROW_MM = 8.0            # 行の高さ（mm）
DEFAULT_ROWS = 60               # 行の数
DEFAULT_COLS = 26               # 列の数（A〜Z）
MAX_ROWS = 1000
MAX_COLS = 200
MIN_SIZE_MM = 1.0               # 列の幅・行の高さの最小（mm）
MAX_SIZE_MM = 300.0             # 列の幅・行の高さの最大（mm）
DEFAULT_SHEET_NAME = "シート"
MAX_PAGES = 50                  # 1つのシートの、横・縦それぞれのページ数の上限
# セルの字の大きさ（ポイント。シートごと。表の全体を1ページに収めるため、字を小さくすることがある。2026-11-28 班長指示）
DEFAULT_FONT_SIZE = 10.5
MIN_FONT_SIZE, MAX_FONT_SIZE = 5.0, 24.0

# 線の種類（罫線とコネクタで共通。VAコネクトと同じ4種類）。太さなどは lines.LINE_STYLES
THIN, DOTTED, THICK, DOUBLE = "細線", "点線", "太線", "二重線"
LINE_KINDS = (THIN, DOTTED, THICK, DOUBLE)

# コネクタの向き（VAコネクトの［右へ］［下へ］）
RIGHT, DOWN = "右へ", "下へ"
DIRECTIONS = (RIGHT, DOWN)

# 罫線の引き方（set_borders の mode）
BORDER_ALL, BORDER_OUTSIDE, BORDER_TOP, BORDER_BOTTOM, BORDER_LEFT, BORDER_RIGHT, BORDER_NONE = (
    "格子", "外枠", "上罫線", "下罫線", "左罫線", "右罫線", "枠なし")
BORDER_MODES = (BORDER_ALL, BORDER_OUTSIDE, BORDER_TOP, BORDER_BOTTOM, BORDER_LEFT, BORDER_RIGHT, BORDER_NONE)
# 斜線の向き（Excel の斜線の罫線と同じ2つ。両方を引いた範囲は×に見える）
DIAG_DOWN, DIAG_UP = "右下がり", "右上がり"
DIAG_DIRS = (DIAG_DOWN, DIAG_UP)

# リボンの［罫線］のメニュー：Excel の［罫線］のメニューと同じ項目・並び・アクセスキー（2026-11-28 班長指示）。
# (項目の名前, アクセスキー, 引き方, 線の種類, アイコン)。None は区切りの線。罫線の線の種類は項目で決まり、コネクタの
# ［線の種類］とは別にする。最後の斜線の2つは、Excel のメニューにはない VA Table だけの項目で、引き方は斜線の向きの組
# （2026-12-05 班長指示。はじめは×だけを「コネクタ」の組のボタンにしたが、セルの罫線から選べるようにし、斜線も足した。
# ×は、2つの斜線を引けば足りるので、項目にしない（同日 班長指示「右上がりと右下がりのコマンドがあれば、「✕」は不要」）。
# アクセスキーは Excel のメニューで使っていない D・U）
BORDER_COMMANDS = (
    ("下罫線", "O", BORDER_BOTTOM, THIN, "border_bottom"),
    ("上罫線", "P", BORDER_TOP, THIN, "border_top"),
    ("左罫線", "L", BORDER_LEFT, THIN, "border_left"),
    ("右罫線", "R", BORDER_RIGHT, THIN, "border_right"),
    None,
    ("枠なし", "N", BORDER_NONE, None, "border_none"),
    ("格子", "A", BORDER_ALL, THIN, "border_all"),
    ("外枠", "S", BORDER_OUTSIDE, THIN, "border_outside"),
    ("太い外枠", "T", BORDER_OUTSIDE, THICK, "border_thick_outside"),
    None,
    ("下二重罫線", "B", BORDER_BOTTOM, DOUBLE, "border_bottom_double"),
    ("下太罫線", "H", BORDER_BOTTOM, THICK, "border_bottom_thick"),
    None,
    ("右下がり斜線", "D", (DIAG_DOWN,), THIN, "diag_down"),
    ("右上がり斜線", "U", (DIAG_UP,), THIN, "diag_up"),
)
BORDER_COMMAND = {c[0]: c for c in BORDER_COMMANDS if c}

_ADDRESS_RE = re.compile(r"^([A-Z]{1,3})([1-9][0-9]{0,4})$")


def col_name(c):
    """列の番号（0 から）を名前にする（0 → A、25 → Z、26 → AA）。"""
    name = ""
    c += 1
    while c > 0:
        c, rest = divmod(c - 1, 26)
        name = chr(ord("A") + rest) + name
    return name


def col_index(name):
    """列の名前を番号（0 から）にする。"""
    n = 0
    for ch in name:
        n = n * 26 + ord(ch) - ord("A") + 1
    return n - 1


def address(r, c):
    """セルの番地（"B3"）。"""
    return f"{col_name(c)}{r + 1}"


def range_address(r1, c1, r2, c2):
    """セルの範囲の番地（1つのセルなら "B3"、そうでなければ "B3:C4"）。"""
    if (r1, c1) == (r2, c2):
        return address(r1, c1)
    return f"{address(r1, c1)}:{address(r2, c2)}"


def parse_range(text):
    """範囲の番地（"B3" か "B3:C4"）を (上の行, 左の列, 下の行, 右の列) にする。読めなければ None。"""
    parts = text.strip().split(":")
    if len(parts) > 2:
        return None
    ends = [parse_address(p) for p in parts]
    if None in ends:
        return None
    (r1, c1), (r2, c2) = ends[0], ends[-1]
    return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


def parse_address(text):
    """番地（"B3"。半角の大文字）を (行, 列) にする。読めなければ None。"""
    m = _ADDRESS_RE.match(text.strip())
    if not m:
        return None
    return int(m.group(2)) - 1, col_index(m.group(1))


@dataclass
class Connector:
    """コネクタ（家系図の線）。始点の範囲から終点の範囲へ引く（VAコネクトと同じ。VAコネクトは Excel で選んだ範囲の
    1つ目を始点、2つ目を終点とし、範囲の全体の位置と大きさで線を置く）。

    ・始点の範囲は (r1, c1)〜(r1b, c1b)、終点の範囲は (r2, c2)〜(r2b, c2b)（左上と右下のセル。1つのセルなら同じ）。
    ・direction が「右へ」なら、終点の範囲の左端（高さの中央）につなぐ。「下へ」なら、上端（幅の中央）につなぐ。
    ・from_center が偽なら始点の範囲の外周（右へは右端、下へは下端）から、真なら範囲の中央から引く。どちらも、
      右へは範囲の高さの中央、下へは幅の中央の位置になる。
    ・始点と終点の線の高さ（下へは横の位置）が同じなら直線、そうでなければカギ線（途中で直角に曲がる線）にする。
    ・corner_before_end が真なら、カギ線の角を終点の手前のセル（右へは終点の範囲の左上のセルの1つ左の列の左端、
      下へは1つ上の行の上端）に合わせる。偽なら、始点と終点の真ん中で曲げる。
    ・cross が真なら、線の中央（線の長さの半分の所）に小さな×を付ける（家系図で、離婚した夫婦の線の印。2026-12-05 班長指示）。
    """
    r1: int
    c1: int
    r2: int
    c2: int
    direction: str = RIGHT
    from_center: bool = False
    corner_before_end: bool = True
    kind: str = THIN
    r1b: int = None
    c1b: int = None
    r2b: int = None
    c2b: int = None
    cross: bool = False

    def __post_init__(self):
        self.r1b = self.r1 if self.r1b is None else self.r1b
        self.c1b = self.c1 if self.c1b is None else self.c1b
        self.r2b = self.r2 if self.r2b is None else self.r2b
        self.c2b = self.c2 if self.c2b is None else self.c2b

    @property
    def start(self):
        """始点の範囲 (上の行, 左の列, 下の行, 右の列)。"""
        return self.r1, self.c1, self.r1b, self.c1b

    @property
    def end(self):
        """終点の範囲 (上の行, 左の列, 下の行, 右の列)。"""
        return self.r2, self.c2, self.r2b, self.c2b

    def shift_rows(self, at, n):
        """at 行目の前に n 行を入れたとき（n が負なら、at 行目から -n 行を消したとき）に、範囲を合わせる。範囲の行が
        すべて消えたら False を返す。範囲の中に入れた・消した行は、範囲を広げる・縮める。"""
        ends = [_shift_span(self.r1, self.r1b, at, n), _shift_span(self.r2, self.r2b, at, n)]
        if None in ends:
            return False
        (self.r1, self.r1b), (self.r2, self.r2b) = ends
        return True

    def shift_cols(self, at, n):
        ends = [_shift_span(self.c1, self.c1b, at, n), _shift_span(self.c2, self.c2b, at, n)]
        if None in ends:
            return False
        (self.c1, self.c1b), (self.c2, self.c2b) = ends
        return True


def _shift_box(d, at, n, rows):
    """斜線 (上, 左, 下, 右, 向き)・図 (上, 左, 下, 右, 番号) を、行（rows が偽なら列）の挿入・削除に合わせる（コネクタと同じ）。
    すべて消えたら None。"""
    r1, c1, r2, c2, way = d
    if rows:
        span = _shift_span(r1, r2, at, n)
        return None if span is None else (span[0], c1, span[1], c2, way)
    span = _shift_span(c1, c2, at, n)
    return None if span is None else (r1, span[0], r2, span[1], way)


IMAGE_PADDING_MM = 0.5          # 図と範囲の端の間（罫線に重ならないように）


def fit_picture(box, width, height, padding=IMAGE_PADDING_MM):
    """箱 (左, 上, 右, 下) の内側（端から padding を除く）に、幅 width・高さ height（画素などの比）の図を、縦横の比を保って
    収まるいちばん大きい大きさで中央に置いたときの (左, 上, 右, 下)。"""
    x0, y0, x1, y1 = box
    pad_x, pad_y = min(padding, (x1 - x0) / 4), min(padding, (y1 - y0) / 4)
    room_w, room_h = x1 - x0 - 2 * pad_x, y1 - y0 - 2 * pad_y
    k = min(room_w / max(width, 1), room_h / max(height, 1))
    w, h = width * k, height * k
    left, top = x0 + (x1 - x0 - w) / 2, y0 + (y1 - y0 - h) / 2
    return left, top, left + w, top + h


CROSS_MARK_MM = 2.8              # コネクタの中央の×の幅と高さ（離婚した夫婦の線の印。2026-12-05）


def path_middle(points):
    """折れ線の、長さの半分の所の点。"""
    lengths = [((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 for (x1, y1), (x2, y2) in zip(points, points[1:])]
    rest = sum(lengths) / 2
    for ((x1, y1), (x2, y2)), n in zip(zip(points, points[1:]), lengths):
        if rest <= n and n > 0:
            f = rest / n
            return x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
        rest -= n
    return points[-1]


def overlaps(a, b):
    """2つの範囲 (上, 左, 下, 右) が、1つでも同じセルを含むか。"""
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _shift_span(a, b, at, n):
    """行（列）の番号の範囲 a〜b を、at の前に n 行入れた（n が負なら at から -n 行消した）後の範囲にする。
    すべて消えたら None。"""
    if n >= 0:
        return a + (n if a >= at else 0), b + (n if b >= at else 0)
    gone = range(at, at - n)
    left = [x - (-n if x >= at - n else 0) for x in range(a, b + 1) if x not in gone]
    return (left[0], left[-1]) if left else None


def _shift_title(span, at, n):
    """見出しの行（列）の範囲 (始め, 終わり) を、行（列）の挿入・削除に合わせる（_shift_span と同じ）。なければ None のまま。"""
    return None if span is None else _shift_span(*span, at, n)


# シートごとの、表の外の字 (項目, 呼び名)。ページの上から下の順
AREAS = (("header", "ヘッダー"), ("title", "表題"), ("footer", "フッター"))


@dataclass
class Sheet:
    name: str = DEFAULT_SHEET_NAME
    col_widths: list = field(default_factory=lambda: [DEFAULT_COL_MM] * DEFAULT_COLS)
    row_heights: list = field(default_factory=lambda: [DEFAULT_ROW_MM] * DEFAULT_ROWS)
    cells: dict = field(default_factory=dict)        # (行, 列) → 字（記号入り。空の字は持たない）
    hlines: dict = field(default_factory=dict)       # (行, 列) → 線の種類（その行の上の辺）
    vlines: dict = field(default_factory=dict)       # (行, 列) → 線の種類（その列の左の辺）
    connectors: list = field(default_factory=list)
    # 斜線 [(上の行, 左の列, 下の行, 右の列, 向き)]。範囲の全体の対角に引く。同じ範囲に両方の向きがあれば×（家系図で亡くなった
    # 人の箱。2026-12-05 班長指示）
    diagonals: list = field(default_factory=list)
    # 図 [(上の行, 左の列, 下の行, 右の列, 番号)]。範囲の全体に収めて置く（2026-12-06 班長指示）。番号は文書の中で振り、図の
    # データ（session.Session.images）と結ぶ。データは構文ファイルに書かず、PDF の中にだけ持つ（図は仮名化できないため）
    images: list = field(default_factory=list)
    header: str = ""                                 # ヘッダー（上の余白に出す字。記号入り）
    # 表題：表の上に置く字（記号入り。1行。配置は文書の種類で決まる。表のセルではなく、ヘッダー・フッターと同じように
    # シートごとに決める。2026-11-29 班長指示）。title_rows（各ページに繰り返す行）とは別のもの
    title: str = ""
    footer: str = ""                                 # フッター（下の余白に出す字。記号入り）
    font_size: float = DEFAULT_FONT_SIZE             # セルの字の大きさ（ポイント。PDF に縮めて入れるときは、字も縮む）
    # 字を折り返すセル（Excel の「文字列を折り返す」。2026-11-28 班長指示）。ここにないセルの字は折り返さず、1行のまま、
    # 空いている隣のセルにはみ出す（字のあるセルの手前で切る。Excel と同じ）。セルの中の改行（Shift+Enter）は、どちらでも効く
    wrap: set = field(default_factory=set)
    # このシートを、横・縦それぞれ何ページまでに収めるか（Excel の「次のページ数に合わせて印刷」と同じ。2026-11-29 班長指示）。
    # 字の大きさは縮めることはあっても広げないので、表が小さければ、指定より少ないページになる
    pages_wide: int = 1
    pages_tall: int = 1
    # 各ページの上・左に繰り返す見出しの行・列 (始め, 終わり〔含む〕)。なければ None（Excel の「印刷タイトル」と同じ。
    # 右クリックのメニューで決める。2026-11-29 班長指示）
    title_rows: tuple = None
    title_cols: tuple = None
    # フィルタ（列 → 見せる字）と、隠している行。画面だけのもので、PDF・構文ファイルには関係せず、保存しない（filtering.py。
    # 2026-11-29 班長指示「改める」。はじめは PDF にも反映したが、注意の画面や場合分けが増えたため）
    filters: dict = field(default_factory=dict, compare=False)
    hidden: set = field(default_factory=set, compare=False)

    @property
    def rows(self):
        return len(self.row_heights)

    @property
    def cols(self):
        return len(self.col_widths)

    # ---------- 字 ----------

    def text(self, r, c):
        return self.cells.get((r, c), "")

    def set_text(self, r, c, text):
        if text:
            self.cells[(r, c)] = text
        else:
            self.cells.pop((r, c), None)

    def has_content(self):
        """表に字・罫線・コネクタ・斜線・図のどれかがあるか（ないときは、表とプレビューに現在行の地の色を付けない。字のない白紙で
        1行目だけが灰色に見えないように。VA Document の現在行の強調表示と同じ。2026-12-02）。"""
        return bool(self.cells or self.hlines or self.vlines or self.connectors or self.diagonals or self.images)

    # ---------- フィルタで隠れた行 ----------

    def shown_rows(self, first=0, last=None):
        """first から last（省けばいちばん下。含む）までの、隠れていない行。"""
        last = self.rows - 1 if last is None else last
        return [r for r in range(first, last + 1) if r not in self.hidden]

    def step_row(self, r, step):
        """r 行目から step（+1 下・-1 上）の向きの、次の隠れていない行。なければ r。"""
        k = r + step
        while 0 <= k < self.rows:
            if k not in self.hidden:
                return k
            k += step
        return r

    # ---------- 位置（mm。シートの左上から） ----------

    def col_x(self, c):
        """c 列目の左端の位置（mm）。c が列の数なら右端。"""
        return sum(self.col_widths[:c])

    def row_y(self, r):
        return sum(self.row_heights[:r])

    def cell_box(self, r, c):
        """セルの (左, 上, 右, 下)（mm）。"""
        x, y = self.col_x(c), self.row_y(r)
        return x, y, x + self.col_widths[c], y + self.row_heights[r]

    def used_size(self):
        """使っている範囲の (行の数, 列の数)。字・罫線・コネクタ・斜線・図のあるいちばん下の行と右の列まで（左上の空いた行・列は、
        余白として残す）。何もなければ (1, 1)。PDF には、この範囲を指定のページ数に分けて入れる。"""
        rows, cols = 1, 1
        for (r, c) in self.cells:
            rows, cols = max(rows, r + 1), max(cols, c + 1)
        for (r, c) in self.hlines:
            rows, cols = max(rows, r), max(cols, c + 1)
        for (r, c) in self.vlines:
            rows, cols = max(rows, r + 1), max(cols, c)
        for k in self.connectors:
            rows = max(rows, k.r1b + 1, k.r2b + 1)
            cols = max(cols, k.c1b + 1, k.c2b + 1)
        for _, _, r2, c2, _ in self.diagonals + self.images:
            rows, cols = max(rows, r2 + 1), max(cols, c2 + 1)
        return min(rows, self.rows), min(cols, self.cols)

    # ---------- 罫線 ----------

    def set_borders(self, r1, c1, r2, c2, mode, kind=THIN):
        """範囲（両端を含む）に罫線を引く・消す。mode は BORDER_MODES のいずれか。［枠なし］は、範囲にかかる斜線も消す。"""
        r1, r2 = sorted((r1, r2))
        c1, c2 = sorted((c1, c2))

        def h(r, c, value):
            if value:
                self.hlines[(r, c)] = value
            else:
                self.hlines.pop((r, c), None)

        def v(r, c, value):
            if value:
                self.vlines[(r, c)] = value
            else:
                self.vlines.pop((r, c), None)
        if mode == BORDER_NONE:
            # 斜線も消す（Excel の［枠なし］も斜線を消す。2026-12-05 にこの PC の Excel で確かめた）
            self.diagonals = [d for d in self.diagonals if not overlaps(d, (r1, c1, r2, c2))]
            for r in range(r1, r2 + 2):
                for c in range(c1, c2 + 1):
                    h(r, c, None)
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 2):
                    v(r, c, None)
            return
        if mode == BORDER_ALL:
            for r in range(r1, r2 + 2):
                for c in range(c1, c2 + 1):
                    h(r, c, kind)
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 2):
                    v(r, c, kind)
            return
        if mode in (BORDER_OUTSIDE, BORDER_TOP):
            for c in range(c1, c2 + 1):
                h(r1, c, kind)
        if mode in (BORDER_OUTSIDE, BORDER_BOTTOM):
            for c in range(c1, c2 + 1):
                h(r2 + 1, c, kind)
        if mode in (BORDER_OUTSIDE, BORDER_LEFT):
            for r in range(r1, r2 + 1):
                v(r, c1, kind)
        if mode in (BORDER_OUTSIDE, BORDER_RIGHT):
            for r in range(r1, r2 + 1):
                v(r, c2 + 1, kind)

    def overflow_cols(self, r, c, left_mm, right_mm):
        """折り返さないセル (r, c) の字が、左端 left_mm から右端 right_mm（mm。シートの左端から）まで広がるとき、字を出して
        よい列の範囲 (始めの列, 終わりの列) を返す。セルからはみ出す分は、字のない隣のセルへ広げ、字のあるセルの手前で止める
        （Excel と同じ。2026-11-28 班長指示）。"""
        c1 = c2 = c
        while c2 + 1 < self.cols and self.col_x(c2 + 1) < right_mm - 1e-6 and not self.text(r, c2 + 1):
            c2 += 1
        while c1 > 0 and self.col_x(c1) > left_mm + 1e-6 and not self.text(r, c1 - 1):
            c1 -= 1
        return c1, c2

    def rows_to_fit(self, before):
        """変える前の形 before（None なら新しいシート）と比べて、字が入るかを確かめ直す行。字・折り返し・列の幅・字の大きさが
        変わった行だけ（行の高さだけを利用者が変えた行は、広げ直さない）。"""
        all_rows = {r for r, _ in self.cells}
        if before is None or before.font_size != self.font_size:
            return all_rows
        rows = {r for (r, c) in set(before.cells) | set(self.cells) if before.text(r, c) != self.text(r, c)}
        rows |= {r for r, _ in before.wrap ^ self.wrap}
        widths = {c for c, (a, b) in enumerate(zip(before.col_widths, self.col_widths)) if a != b}
        rows |= {r for r, c in self.cells if c in widths}
        return {r for r in rows if r < self.rows}

    # ---------- 行・列の挿入と削除 ----------

    def insert_rows(self, at, n=1):
        """at 行目の前に n 行を入れる（入れた行の高さは、at 行目と同じ）。"""
        n = min(n, MAX_ROWS - self.rows)
        if n <= 0:
            return 0
        height = self.row_heights[min(at, self.rows - 1)] if self.rows else DEFAULT_ROW_MM
        self.row_heights[at:at] = [height] * n
        self.cells = {(r + n if r >= at else r, c): t for (r, c), t in self.cells.items()}
        self.wrap = {(r + n if r >= at else r, c) for (r, c) in self.wrap}
        self.title_rows = _shift_title(self.title_rows, at, n)
        self.hlines = {(r + n if r > at else r, c): k for (r, c), k in self.hlines.items()}
        self.vlines = {(r + n if r >= at else r, c): k for (r, c), k in self.vlines.items()}
        for k in self.connectors:
            k.shift_rows(at, n)
        self.diagonals = [_shift_box(d, at, n, True) for d in self.diagonals]
        self.images = [_shift_box(d, at, n, True) for d in self.images]
        return n

    def delete_rows(self, at, n=1):
        """at 行目から n 行を消す（その行の字・罫線を消す。コネクタは、始点か終点の範囲の行がすべて消えたら消し、
        そうでなければ範囲を縮める。斜線・図も同じ）。行は1行は残す。"""
        n = min(n, self.rows - at, self.rows - 1)
        if n <= 0:
            return 0
        del self.row_heights[at:at + n]
        gone = range(at, at + n)
        self.cells = {(r - n if r >= at + n else r, c): t for (r, c), t in self.cells.items() if r not in gone}
        self.wrap = {(r - n if r >= at + n else r, c) for (r, c) in self.wrap if r not in gone}
        self.title_rows = _shift_title(self.title_rows, at, -n)
        # 消した行の上の辺は消し、消した範囲の下の辺は、残った行の上の辺としてそのまま残す
        self.hlines = {(r - n if r >= at + n else r, c): k for (r, c), k in self.hlines.items()
                       if not at <= r < at + n}
        self.vlines = {(r - n if r >= at + n else r, c): k for (r, c), k in self.vlines.items() if r not in gone}
        self.connectors = [k for k in self.connectors if k.shift_rows(at, -n)]
        self.diagonals = [d for d in (_shift_box(d, at, -n, True) for d in self.diagonals) if d]
        self.images = [d for d in (_shift_box(d, at, -n, True) for d in self.images) if d]
        return n

    def insert_cols(self, at, n=1):
        n = min(n, MAX_COLS - self.cols)
        if n <= 0:
            return 0
        width = self.col_widths[min(at, self.cols - 1)] if self.cols else DEFAULT_COL_MM
        self.col_widths[at:at] = [width] * n
        self.cells = {(r, c + n if c >= at else c): t for (r, c), t in self.cells.items()}
        self.wrap = {(r, c + n if c >= at else c) for (r, c) in self.wrap}
        self.title_cols = _shift_title(self.title_cols, at, n)
        self.hlines = {(r, c + n if c >= at else c): k for (r, c), k in self.hlines.items()}
        self.vlines = {(r, c + n if c > at else c): k for (r, c), k in self.vlines.items()}
        for k in self.connectors:
            k.shift_cols(at, n)
        self.diagonals = [_shift_box(d, at, n, False) for d in self.diagonals]
        self.images = [_shift_box(d, at, n, False) for d in self.images]
        return n

    def delete_cols(self, at, n=1):
        n = min(n, self.cols - at, self.cols - 1)
        if n <= 0:
            return 0
        del self.col_widths[at:at + n]
        gone = range(at, at + n)
        self.cells = {(r, c - n if c >= at + n else c): t for (r, c), t in self.cells.items() if c not in gone}
        self.wrap = {(r, c - n if c >= at + n else c) for (r, c) in self.wrap if c not in gone}
        self.title_cols = _shift_title(self.title_cols, at, -n)
        self.hlines = {(r, c - n if c >= at + n else c): k for (r, c), k in self.hlines.items() if c not in gone}
        self.vlines = {(r, c - n if c >= at + n else c): k for (r, c), k in self.vlines.items()
                       if not at <= c < at + n}
        self.connectors = [k for k in self.connectors if k.shift_cols(at, -n)]
        self.diagonals = [d for d in (_shift_box(d, at, -n, False) for d in self.diagonals) if d]
        self.images = [d for d in (_shift_box(d, at, -n, False) for d in self.images) if d]
        return n

    # ---------- コネクタ ----------

    def range_box(self, r1, c1, r2, c2):
        """範囲（両端のセルを含む）の (左, 上, 右, 下)（mm）。"""
        return self.col_x(c1), self.row_y(r1), self.col_x(c2 + 1), self.row_y(r2 + 1)

    def connector_path(self, k):
        """コネクタの折れ線の点 [(x, y)]（mm。シートの左上から）。VAコネクトの AddConector と同じ位置にする
        （始点・終点の範囲の全体の位置と大きさで決める。VAコネクトの rngBegin・rngEnd の Left・Top・Width・Height）。"""
        x1, y1, x2, y2 = self.range_box(*k.start)
        ex1, ey1, ex2, ey2 = self.range_box(*k.end)
        if k.direction == RIGHT:
            bx = (x1 + x2) / 2 if k.from_center else x2
            by = (y1 + y2) / 2
            ex, ey = ex1, (ey1 + ey2) / 2
            if abs(by - ey) < 1e-9:
                return [(bx, by), (ex, ey)]
            length = ex - bx
            corner = bx + length / 2
            if k.corner_before_end and k.c2 > 0:
                before = self.col_widths[k.c2 - 1]
                if length != 0 and length > before:
                    corner = ex - before
            return [(bx, by), (corner, by), (corner, ey), (ex, ey)]
        bx = (x1 + x2) / 2
        by = (y1 + y2) / 2 if k.from_center else y2
        ex, ey = (ex1 + ex2) / 2, ey1
        if abs(bx - ex) < 1e-9:
            return [(bx, by), (ex, ey)]
        length = ey - by
        corner = by + length / 2
        if k.corner_before_end and k.r2 > 0:
            before = self.row_heights[k.r2 - 1]
            if length != 0 and length > before:
                corner = ey - before
        return [(bx, by), (bx, corner), (ex, corner), (ex, ey)]

    def connector_cross(self, k):
        """コネクタの中央の×の2本の線 [[(x, y), (x, y)], [(x, y), (x, y)]]（mm）。中央は、線の長さの半分の所（曲がる線でも、
        線をたどった半分の所）。×の大きさは、線の太さや種類によらず同じ（CROSS_MARK_MM）。"""
        x, y = path_middle(self.connector_path(k))
        a = CROSS_MARK_MM / 2
        return [[(x - a, y - a), (x + a, y + a)], [(x - a, y + a), (x + a, y - a)]]

    # ---------- 斜線と×（家系図で亡くなった人の箱。2026-12-05 班長指示） ----------

    def diagonal_path(self, d):
        """斜線 (上, 左, 下, 右, 向き) の線の両端 [(x, y), (x, y)]（mm。シートの左上から）。範囲の全体の、右下がりは左上から
        右下、右上がりは左下から右上。"""
        x1, y1, x2, y2 = self.range_box(*d[:4])
        return [(x1, y1), (x2, y2)] if d[4] == DIAG_DOWN else [(x1, y2), (x2, y1)]

    def toggle_diagonals(self, boxes, ways):
        """範囲ごとに、ways の向きの斜線を引く（ways が両方の向きなら×）。選んだ範囲のどれにも、ways のどの向きにも、かかる
        斜線がすでにあれば、引かずに、かかる ways の向きの斜線を消す（同じ項目で消せるように。箱の中の1つのセルを選んでも
        消える）。そうでなければ、かかる ways の向きの斜線を消してから引く（右下がりだけの箱に×を選べば、×にする）。
        引いたら True、消したら False を返す。"""
        boxes = list(dict.fromkeys(tuple(b) for b in boxes))
        hit = lambda d: d[4] in ways and any(overlaps(d, b) for b in boxes)
        covered = all(any(d[4] == w and overlaps(d, b) for d in self.diagonals) for b in boxes for w in ways)
        self.diagonals = [d for d in self.diagonals if not hit(d)]
        if covered:
            return False
        self.diagonals += [b + (w,) for b in boxes for w in ways]
        return True

    # ---------- 図（2026-12-06 班長指示） ----------

    def image_box(self, image, width, height):
        """図 (上, 左, 下, 右, 番号) を置く (左, 上, 右, 下)（mm。シートの左上から）。width・height は図の画素の数（縦横の比）。"""
        return fit_picture(self.range_box(*image[:4]), width, height)

    def put_image(self, box, number):
        """範囲 box (上, 左, 下, 右) に図を置く。範囲にかかる図があれば、取り替える（Excel の［セルに配置］で、図のあるセルに
        入れたときと同じ）。"""
        self.remove_images([box])
        self.images.append(tuple(box) + (number,))

    def images_in(self, boxes):
        """範囲 boxes のどれかに、1つでもセルがかかる図。"""
        return [d for d in self.images if any(overlaps(d, b) for b in boxes)]

    def remove_images(self, boxes):
        """範囲 boxes のどれかにかかる図を消し、消した数を返す（箱の中の1つのセルを選んでも消える。斜線と同じ）。"""
        gone = self.images_in(boxes)
        self.images = [d for d in self.images if d not in gone]
        return len(gone)

def check_connector(direction, start, end):
    """コネクタを引けるかを確かめ、引けなければ理由の文を返す（引けるなら None）。start・end は始点・終点の範囲
    (上の行, 左の列, 下の行, 右の列)。VAコネクトと同じく、「右へ」は終点が始点より右に、「下へ」は終点が始点より下に
    あるときに使う（範囲が重なっていては、引けない）。"""
    if start == end:
        return "始点と終点に、別のセルを選んでください。"
    if direction == RIGHT and end[1] <= start[3]:
        return "「右へ」は、終点のセルが始点のセルより右にあるときに使います。"
    if direction == DOWN and end[0] <= start[2]:
        return "「下へ」は、終点のセルが始点のセルより下にあるときに使います。"
    return None


@dataclass
class Book:
    sheets: list = field(default_factory=lambda: [Sheet(name=f"{DEFAULT_SHEET_NAME}1")])

    def copy(self):
        return copy.deepcopy(self)

    def sheet_names(self):
        return [s.name for s in self.sheets]

    def new_sheet_name(self):
        n = len(self.sheets) + 1
        names = set(self.sheet_names())
        while f"{DEFAULT_SHEET_NAME}{n}" in names:
            n += 1
        return f"{DEFAULT_SHEET_NAME}{n}"

    def image_numbers(self):
        """表に置いた図の番号（すべてのシート）。"""
        return {d[4] for s in self.sheets for d in s.images}

    def is_empty(self):
        """白紙か（シートが1つで、名前のほかは、できたばかりのシートと同じ。絞り込みは画面の状態なので数えない）。"""
        return len(self.sheets) == 1 and self.sheets[0] == Sheet(name=self.sheets[0].name)

    def all_texts(self):
        """すべての字（セル・表題・ヘッダー・フッター）を、(シートの番号, 場所, 字) で返す。場所は (行, 列) か
        AREAS の鍵。順は、ヘッダー、表題、セル、フッター。"""
        for i, s in enumerate(self.sheets):
            if s.header:
                yield i, "header", s.header
            if s.title:
                yield i, "title", s.title
            for key in sorted(s.cells):
                yield i, key, s.cells[key]
            if s.footer:
                yield i, "footer", s.footer

    def map_texts(self, func):
        """すべての字を func(字) で置き換える（仮名化・解除で記号を入れ替えるとき）。"""
        for s in self.sheets:
            s.header = func(s.header) if s.header else s.header
            s.title = func(s.title) if s.title else s.title
            # フィルタの字はセルの字の写しなので、同じように置き換える（仮名化した後も、同じ行を見せるように）
            s.filters = {c: {func(v) if v else v for v in allowed} for c, allowed in s.filters.items()}
            s.footer = func(s.footer) if s.footer else s.footer
            for key in list(s.cells):
                s.set_text(*key, func(s.cells[key]))


def validate_name(name, others):
    """シートの名前を確かめ、使えなければ理由の文を返す（使えるなら None）。"""
    name = name.strip()
    if not name:
        return "シートの名前を入れてください。"
    if len(name) > 31:
        return "シートの名前は 31 字までにしてください。"
    if any(ch in name for ch in "[]\n\t"):
        return "シートの名前に、半角の [ ] と、タブ・改行は使えません。"
    if name in others:
        return f"「{name}」という名前のシートが、すでにあります。"
    return None
