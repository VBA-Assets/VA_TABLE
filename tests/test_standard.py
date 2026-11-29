"""標準（VAプロジェクト\\標準\\01・02）に沿っているかの試験（雛形の試験を、VA Table の画面に合わせたもの）。"""
import re
from pathlib import Path

from va_table import APP_NAME, VERSION_LABEL, __version__, config, diagnostics


def test_version_label():
    """版は1か所（__init__.py）にあり、表示は「Ver」と点なしの3文字（標準 01「版」）。"""
    assert re.fullmatch(r"Ver[0-9A-Z]{3}", VERSION_LABEL)
    assert VERSION_LABEL == "Ver" + __version__.replace(".", "")


def test_title(app):
    """題名は「＊名前 - ツールの名前」。版・説明を入れない（標準 01「ウィンドウとメッセージの題名」）。"""
    assert app.title_text() == f"新しい文書 - {APP_NAME}"
    app.set_cell_text(0, 0, "架空の字")
    assert app.title_text() == f"＊新しい文書 - {APP_NAME}"
    assert "Ver" not in app.title_text()


def test_menu_labels(app):
    """メニュー（標準 02「メニュー」）：画面が開く項目は全角の「…」、［終了］は置かない、［ヘルプ］の形。"""
    def labels(menu):
        return [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) == "command"]

    file_labels = labels(app.menus["ファイル"])
    assert file_labels == ["開く…", "保存", "閉じる", "オプション…"]
    for name in ("新規作成", "名前を付けて保存", "コピーとして開く", "終了"):
        assert name not in file_labels
    assert labels(app.menus["ヘルプ"]) == ["診断情報をコピー", f"{APP_NAME} について"]


def test_close_returns_to_blank(app, monkeypatch):
    """［閉じる］は白紙の文書に戻し、白紙のまま変えていない間は押せない（標準 02「メニュー」）。"""
    menu = app.menus["ファイル"]
    assert app.is_blank() and menu.entrycget("閉じる", "state") == "disabled"
    app.set_cell_text(0, 0, "架空の字")
    assert menu.entrycget("閉じる", "state") == "normal"
    from tkinter import messagebox
    monkeypatch.setattr(messagebox, "askyesnocancel", lambda *a, **k: False)     # 保存しない
    app.on_close_document()
    assert app.is_blank() and app.current_sheet.text(0, 0) == ""
    assert menu.entrycget("閉じる", "state") == "disabled"


def test_about_text(app):
    """「について」は5行（標準 01「について」）。"""
    lines = app.about_text().split("\n")
    assert lines[0] == f"{APP_NAME}  {VERSION_LABEL}"
    assert lines[1] and lines[2] == ""
    assert lines[3:] == ["VBAアセット（vba-assets.net）", "MIT License"]


def test_diagnostics_has_no_content(app, tmp_path):
    """診断情報に、表の中身・仮名化した語・シートの名前・例外の文が入らない（標準 02「診断情報」）。"""
    app.set_cell_text(0, 0, "架空の依頼者名")
    app.session.dictionary.register("架空の依頼者名", "人名", "Ａ")
    app.current_sheet.name = "架空のシート名"
    try:
        open(tmp_path / "ない" / "架空のファイル.txt", encoding="utf-8")
    except OSError as e:
        app.errors.record(e, "開く")
    text = app.diagnostic_text()
    for s in ("架空", str(tmp_path), "〔人名Ａ〕"):
        assert s not in text
    assert "FileNotFoundError" in text


def test_settings_go_to_config_dir(_config_dir):
    """設定は、差し替えた場所に書かれる（班長の %APPDATA% に書かない）。"""
    config.save(config.AppConfig(orientation="Landscape"))
    assert (_config_dir / "settings.json").is_file()
    assert config.load().orientation == "Landscape"
    assert diagnostics.errors_path().parent == _config_dir


def test_files_are_lf():
    """作業フォルダのテキストの改行は LF（標準 02「git」）。"""
    root = Path(__file__).resolve().parents[1]
    for path in list((root / "src").rglob("*.py")) + list((root / "tests").glob("*.py")):
        assert b"\r\n" not in path.read_bytes(), path.name


def test_config_list_font_and_zoom_are_checked():
    """設定ファイルの、一覧の字の大きさ・表の倍率がおかしければ、既定に戻す。"""
    c = config.AppConfig(vatb_folder="x", list_font_size=99, list_line_spacing_pt="3", table_zoom=33)
    assert (c.list_font_size, c.list_line_spacing_pt, c.table_zoom) == (config.LIST_FONT_SIZE, config.LIST_LINE_SPACING, 100)
    c = config.AppConfig(vatb_folder="x", list_font_size=12, table_zoom=150)
    assert (c.list_font_size, c.table_zoom) == (12, 150)
