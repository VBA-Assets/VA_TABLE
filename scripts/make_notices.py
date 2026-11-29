"""使っている部品のライセンスの表示（THIRD_PARTY_NOTICES.txt）を作る（標準 01「オープンソースとライセンス」。VA Request・VA Case と同じ作り）。

exe に入る部品のライセンスの全文を、いま入っている部品のファイルから集める。部品を足したとき・版を上げたときは、
COMPONENTS に書き足して作り直し、コミットする（exe に入る部品は、PyInstaller の build\\<名前>\\PKG-00.toc・
PYZ-00.toc で確かめられる）。tests\\test_license.py の RUNTIME_PACKAGES にも書き足す。

実行のしかた：
    python scripts\\make_notices.py
"""

from __future__ import annotations

import importlib.metadata as metadata
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "THIRD_PARTY_NOTICES.txt"
PY_HOME = Path(sys.base_prefix)
sys.path.insert(0, str(ROOT / "src"))
from va_table import APP_NAME, FILE_STEM  # noqa: E402


def _dist_license_files(dist: str) -> list[Path]:
    """配布 dist の dist-info の licenses の下のファイル。なければ dist-info の LICENSE などのファイル。"""
    d = metadata.distribution(dist)
    out, fallback = [], []
    for f in d.files or []:
        s = str(f).replace("\\", "/")
        if ".dist-info/licenses/" in s:
            out.append(Path(d.locate_file(f)))
        elif ".dist-info/" in s and s.rsplit("/", 1)[-1].upper().startswith(("LICENSE", "COPYING", "LICENCE")):
            fallback.append(Path(d.locate_file(f)))
    return sorted(out or fallback)


# (表示する名前, 配布の名前〔版を読む。None は版を書かない〕, 用途, ライセンス, 全文〔ファイルの並び か 関数〕)
# 部品を足したら、ここに足す（例：("ReportLab", "reportlab", "PDF の作成", "BSD License", lambda: _dist_license_files("reportlab"))）
COMPONENTS = [
    ("Python", None, "プログラムの言語（exe に入る）", "PSF License Version 2（Windows 版に入っている部品のライセンスを含む）",
     [PY_HOME / "LICENSE.txt"]),
    ("Tcl/Tk", None, "画面", "Tcl/Tk License（BSD 形式）", [PY_HOME / "tcl" / "tk8.6" / "license.terms"]),
    ("ReportLab", "reportlab", "PDF の作成（字・罫線・線を描く）", "BSD License", lambda: _dist_license_files("reportlab")),
    ("pypdf", "pypdf", "PDF の仕上げ（識別子・文書情報）と、識別子の読み出し", "BSD License（3条項）",
     lambda: _dist_license_files("pypdf")),
    ("pdfplumber", "pdfplumber", "PDF の字の読み取り（開き直したときの対応表の作り直し）", "MIT License",
     lambda: _dist_license_files("pdfplumber")),
    ("pdfminer.six", "pdfminer.six", "PDF の字の読み取り（pdfplumber が使う）", "MIT License",
     lambda: _dist_license_files("pdfminer.six")),
    ("charset-normalizer", "charset-normalizer", "文字コードの判定（pdfminer.six が使う）", "MIT License",
     lambda: _dist_license_files("charset-normalizer")),
    ("cryptography", "cryptography", "暗号化された PDF を読む（pdfminer.six が使う）",
     "Apache License 2.0 または BSD License（3条項）。どちらかを選べる", lambda: _dist_license_files("cryptography")),
    ("cffi", "cffi", "cryptography が使う", "MIT License", lambda: _dist_license_files("cffi")),
    ("pycparser", "pycparser", "cffi が使う", "BSD License（3条項）", lambda: _dist_license_files("pycparser")),
    ("pypdfium2", "pypdfium2", "プレビュー・印刷（PDF のページを画像にする）。Google の PDFium と、PDFium が使う部品を含む",
     "Apache License 2.0・BSD License（3条項）。PDFium と、PDFium が使う部品のライセンスも写す",
     lambda: _dist_license_files("pypdfium2")),
    ("openpyxl", "openpyxl", "Excel のファイルの取り込み", "MIT License", lambda: _dist_license_files("openpyxl")),
    ("et_xmlfile", "et_xmlfile", "openpyxl が使う", "MIT License", lambda: _dist_license_files("et_xmlfile")),
    ("fontTools", "fonttools", "書体の埋め込みの許可の確かめ", "MIT License", lambda: _dist_license_files("fonttools")),
    ("Pillow", "pillow", "ボタンのアイコン・プレビューの画像", "MIT-CMU License", lambda: _dist_license_files("pillow")),
    ("Fluent UI System Icons", None, "ボタンのアイコン（VA Document から写したもの）", "MIT License",
     [ROOT / "src" / "va_table" / "icons" / "LICENSE"]),
    ("IPAフォント（IPA明朝・IPAゴシック）Ver.003.03", None,
     "Mac など、ＭＳ 明朝のない PC で PDF に埋め込む書体（ソースの assets/fonts に同梱。exe には入らない）",
     "IPAフォントライセンス v1.0", [ROOT / "assets" / "fonts" / "IPA_Font_License_Agreement_v1.0.txt"]),
    ("PyInstaller", "pyinstaller", "実行ファイルの作成（ブートローダーが exe に入る）",
     "GNU General Public License 第2版以降（ブートローダーの例外条項付き）", lambda: _dist_license_files("pyinstaller")),
]


def build() -> Path:
    parts = [
        f"{APP_NAME} が使っている部品のライセンスの表示",
        "",
        f"{APP_NAME} そのものは、MIT License で公開しています（LICENSE）。",
        f"実行ファイル（{FILE_STEM}.exe）には、次の部品が入っています。",
        "",
    ]
    for name, dist, use, lic, files in COMPONENTS:
        if name == "Python":
            version = sys.version.split()[0]
        elif name == "Tcl/Tk":
            import tkinter
            version = str(tkinter.Tcl().eval("info patchlevel"))
        else:
            version = metadata.version(dist) if dist else ""
        parts += ["=" * 78, f"{name} {version}".rstrip(), f"用途：{use}", f"ライセンス：{lic}", "=" * 78]
        paths = files() if callable(files) else files
        paths = [p for p in paths if Path(p).is_file()]
        if not paths:
            raise SystemExit(f"{name} のライセンスの文が見つかりません。")
        for path in paths:
            parts += [f"--- {path.name} ---", path.read_text(encoding="utf-8-sig", errors="replace").rstrip(), ""]
        parts.append("")
    OUTPUT.write_text("\n".join(parts) + "\n", encoding="utf-8", newline="\n")
    return OUTPUT


if __name__ == "__main__":
    print(f"作りました：{build()}")
