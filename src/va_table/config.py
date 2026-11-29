"""この PC だけの設定ファイル（標準 02「設定ファイル」）。

置き場所は %APPDATA%\\VA Table\\settings.json（Windows 以外はホームの .va_table）。試験では、環境変数
VA_TABLE_CONFIG_DIR で置き場所を差し替える（班長の設定に書かない）。
書くのは、最後に使った文書の種類・ページ番号・向き、構文ファイルのフォルダ、PDF を保存したフォルダの一覧（構文ファイルから
PDF を探すため）、ウィンドウの大きさ・位置・欄の幅と表示、オプションの値だけで、表の中身・辞書・対応表は書かない。
フォルダの名前に実名が入ることがあるので、設定ファイルは AI に渡さない（マニュアルに書く）。
"""
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import APP_NAME
from .doctypes import DEFAULT_DOC_TYPE, DOC_TYPES, ORIENTATION_LABELS, PAGE_NUMBER_BOTTOM_CENTER, PAGE_NUMBER_LABELS, \
    PORTRAIT

ENV_DIR = "VA_TABLE_CONFIG_DIR"
MAX_PDF_FOLDERS = 50
# オプションの「シートの一覧・仮名リスト」の字（VA Document の「ナビゲーション・仮名リスト」と同じ。範囲も同じ）。
# 字の大きさの既定は、VA Document の 9 ポイントより大きい 11 ポイント（VA Document のエディターの既定）にした
# （2026-11-28 班長指摘「シート名の字が小さい」）
FONT_SIZE_RANGE = (8, 20)
NAV_LINE_SPACING_RANGE = (0, 15)
LIST_FONT_SIZE = 11
LIST_LINE_SPACING = 3
# 表の表示の倍率（%。画面だけ。PDF には関係しない。2026-11-28 班長指示）
ZOOM_CHOICES = (50, 75, 90, 100, 110, 125, 150, 175, 200)


def config_dir():
    override = os.environ.get(ENV_DIR)
    if override:
        return Path(override)
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".va_table"


def config_path():
    return config_dir() / "settings.json"


def _default_folder():
    from .vatb import default_folder
    return str(default_folder())


@dataclass
class AppConfig:
    doc_type: str = DEFAULT_DOC_TYPE
    page_number: str = PAGE_NUMBER_BOTTOM_CENTER
    orientation: str = PORTRAIT
    vatb_folder: str = ""
    pdf_folders: list = field(default_factory=list)     # 新しく使ったものが先
    window_geometry: str = ""       # 最大化していないときの「幅x高さ+x+y」
    window_zoomed: bool = False
    preview_visible: bool = True    # プレビューを出すか
    preview_width: int = 0          # プレビューの幅（画素。0 は既定）
    sheets_visible: bool = True     # シートの一覧を出すか
    ai_visible: bool = True         # 仮名リストと「AI 連携」の組を出すか（仮名化する語がある文書では、これに関わらず出す）
    ai_prompt: str = ""             # ユーザーによって書き換えられた AI への指示（"" は既定）
    ai_prompt_base: str = ""        # ai_prompt を書き換えたときの既定の指示の SHA-256
    list_font_family: str = ""      # シートの一覧・仮名リストの書体（"" は既定）・字の大きさ・行の間隔（ポイント）
    list_font_size: int = LIST_FONT_SIZE
    list_line_spacing_pt: int = LIST_LINE_SPACING
    table_zoom: int = 100           # 表の表示の倍率（%。ZOOM_CHOICES のどれか）
    show_marks: bool = False        # 表のセルの字を記号付きで出すか（［表示］の［マークダウン］。2026-11-28 班長決定）

    def __post_init__(self):
        if self.doc_type not in DOC_TYPES:
            self.doc_type = DEFAULT_DOC_TYPE
        if self.page_number not in PAGE_NUMBER_LABELS:
            self.page_number = PAGE_NUMBER_BOTTOM_CENTER
        if self.orientation not in ORIENTATION_LABELS:
            self.orientation = PORTRAIT
        for name, default in (("window_zoomed", False), ("preview_visible", True), ("sheets_visible", True),
                              ("ai_visible", True), ("show_marks", False)):
            if not isinstance(getattr(self, name), bool):
                setattr(self, name, default)
        if not _in_range(self.list_font_size, FONT_SIZE_RANGE):
            self.list_font_size = LIST_FONT_SIZE
        if not _in_range(self.list_line_spacing_pt, NAV_LINE_SPACING_RANGE):
            self.list_line_spacing_pt = LIST_LINE_SPACING
        if self.table_zoom not in ZOOM_CHOICES or isinstance(self.table_zoom, bool):
            self.table_zoom = 100
        for name in ("window_geometry", "ai_prompt", "ai_prompt_base", "vatb_folder", "list_font_family"):
            if not isinstance(getattr(self, name), str):
                setattr(self, name, "")
        if not isinstance(self.preview_width, int) or isinstance(self.preview_width, bool) or self.preview_width < 0:
            self.preview_width = 0
        if not isinstance(self.pdf_folders, list):
            self.pdf_folders = []
        self.pdf_folders = [f for f in self.pdf_folders if isinstance(f, str)][:MAX_PDF_FOLDERS]
        if not self.vatb_folder:
            self.vatb_folder = _default_folder()

    def remember_settings(self, settings):
        """文書の設定（vatb.Settings）を、次の新しい文書の既定として覚える。"""
        self.doc_type, self.page_number, self.orientation = settings.doc_type, settings.page_number, settings.orientation

    def remember_pdf_folder(self, folder):
        folder = str(Path(folder).resolve())
        self.pdf_folders = [folder] + [f for f in self.pdf_folders if f != folder][:MAX_PDF_FOLDERS - 1]


def _in_range(value, rng):
    return isinstance(value, int) and not isinstance(value, bool) and rng[0] <= value <= rng[1]


def load(path=None):
    path = Path(path or config_path())
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return AppConfig(**{k: data[k] for k in AppConfig.__dataclass_fields__ if k in data})
    except (OSError, ValueError, TypeError):
        return AppConfig()


def save(cfg, path=None):
    """一時の名前で書いてから置き換える（書きかけのファイルを残さない）。改行を変えないよう、バイトで書く。"""
    path = Path(path or config_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(json.dumps(asdict(cfg), ensure_ascii=False, indent=2).encode("utf-8"))
    os.replace(tmp, path)
