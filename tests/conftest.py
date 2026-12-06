"""試験の道具（標準 02「テスト」）。

設定と誤りの記録は、試験ごとの一時フォルダに置く（班長の設定〔%APPDATA%\\VA Table〕に書かない）。構文ファイルも一時フォルダに置く。
使う字・ファイルの名前はすべて架空のもの（実データは使わない）。
"""
import pytest


@pytest.fixture(autouse=True)
def _config_dir(tmp_path, monkeypatch):
    folder = tmp_path / "設定"
    monkeypatch.setenv("VA_TABLE_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture(autouse=True)
def _no_copied_files(monkeypatch):
    """貼り付けの試験が、利用者の PC のクリップボードにあるファイル（エクスプローラーでコピーしたもの）に左右されないようにする
    （ファイルがあれば字より先に読むため。2026-12-06）。試すときは、試験の中で True に差し替える。"""
    from va_table import clipboard
    monkeypatch.setattr(clipboard, "has_files", lambda: False)


@pytest.fixture
def cfg(tmp_path):
    from va_table import config
    c = config.AppConfig(vatb_folder=str(tmp_path / "構文ファイル"))
    (tmp_path / "構文ファイル").mkdir()
    return c


@pytest.fixture(scope="session")
def _window():
    """画面は、試験の全体で1つだけ作る（Windows の Python では、Tk を作り直すとまれに初期化に失敗する。標準 02「テスト」）。"""
    import gc
    import os
    import tempfile
    from va_table import config
    from va_table.app import MainWindow

    with tempfile.TemporaryDirectory() as folder:
        old = os.environ.get("VA_TABLE_CONFIG_DIR")
        os.environ["VA_TABLE_CONFIG_DIR"] = folder
        window = MainWindow(cfg=config.AppConfig(vatb_folder=folder))
        window.withdraw()
        yield window
        window.destroy()
        if old is None:
            os.environ.pop("VA_TABLE_CONFIG_DIR", None)
        else:
            os.environ["VA_TABLE_CONFIG_DIR"] = old
        gc.collect()


@pytest.fixture
def app(_window, tmp_path):
    """白紙の文書にした画面（試験ごとに、文書と構文ファイルの置き場を新しくする）。"""
    folder = tmp_path / "画面の構文ファイル"
    folder.mkdir()
    _window.cfg.vatb_folder = str(folder)
    _window.cfg.pdf_folders = []
    _window.session.new()
    _window._load_book()
    _window.update_idletasks()
    return _window
