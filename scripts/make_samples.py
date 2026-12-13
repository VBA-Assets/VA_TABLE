"""VA Table の［開く］で読める各形式のサンプルを、サンプル\\ に作る（2026-11-29 班長指示）。人名・地名・金額は、すべて架空。

作るもの：
  相続関係説明図.pdf と SAMPLE23.vatb   VA Table の PDF と構文ファイル（家系図の線と、仮名化した名前の例）
  相続人一覧.xlsx・相続人一覧.xlsm      Excel のファイル（マクロは入れない。和暦の日付・金額・結合・罫線の例）
  相続人一覧.csv（Shift_JIS）・相続人一覧.tsv（UTF-8）
  複数ページ.pdf と SAMPLE45.vatb       複数ページの例（財産目録は横2×縦2、取引履歴は縦3ページ。あわせて7ページ。
                                     見出しの行・列を各ページに繰り返す）
  取引履歴_大きい表.csv               大きい表を読み込んで、ページ数を決める練習用（120 行）

PDF と構文ファイルは、このツール自身（va_table）で作る。文書の情報（作成者など）に、作った人の名前は入れない。
実行のしかた：
    python scripts\\make_samples.py
"""
import csv
import datetime
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "サンプル"
DOC_ID = "SAMPLE23"                     # 構文ファイルの名前（文書ID）を固定する
DOC_ID_PAGES = "SAMPLE45"               # 複数ページの例の文書ID

# 相続人（架空）：(氏名, 続柄, 生年月日, 相続分, 住所)
HEIRS = (
    ("架空花子", "妻", datetime.date(1942, 6, 1), "2分の1", "架空県架空市架空町一丁目2番3号"),
    ("架空一郎", "長男", datetime.date(1965, 11, 20), "6分の1", "架空県架空市架空町一丁目2番3号"),
    ("架空二郎", "二男", datetime.date(1968, 2, 14), "6分の1", "架空県別市二丁目4番5号"),
    ("架空三子", "長女", datetime.date(1972, 9, 30), "6分の1", "架空県別市三丁目6番7号"),
)
DECEASED = ("架空太郎", datetime.date(1938, 3, 15))
# 財産（架空）：(種類, 内容, 評価額)
ASSETS = (("土地", "架空市架空町一丁目の宅地", 12000000), ("建物", "同所の居宅", 3500000), ("預金", "架空銀行の普通預金", 8250000))


def wareki(day):
    for start, era in ((datetime.date(2019, 5, 1), "令和"), (datetime.date(1989, 1, 8), "平成"),
                       (datetime.date(1926, 12, 25), "昭和")):
        if day >= start:
            return f"{era}{day.year - start.year + 1}年{day.month}月{day.day}日"
    return f"{day.year}年{day.month}月{day.day}日"


def make_pdf_and_vatb():
    """VA Table で、家系図（相続関係説明図）と一覧の2シートの表を作り、保存する。"""
    with tempfile.TemporaryDirectory() as folder:
        os.environ["VA_TABLE_CONFIG_DIR"] = folder          # 利用者の設定には書かない
        from va_table import config, vatb
        from va_table.book import Sheet
        from va_table.sheet_lines import (BORDER_ALL, BORDER_BOTTOM, BORDER_OUTSIDE, DOUBLE, DOWN, RIGHT, THICK,
                                          THIN, Connector)
        from va_table.session import Session

        s = Session(config.AppConfig(vatb_folder=str(OUT)))
        s.doc_id = DOC_ID
        s.settings = vatb.Settings("Saiban", "BottomCenter", "Landscape")
        tree = s.book.sheets[0]
        tree.name = "相続関係説明図"
        tree.header = "--: 別紙"
        tree.col_widths[:] = [28.0] * len(tree.col_widths)
        for r in (3, 6):
            tree.row_heights[r] = 17.0
        tree.title = "相続関係説明図"

        def box(relation, name, born):
            """続柄・氏名・生まれた年を、箱の中の3行にする（続柄を箱の上に書くと、子へ下ろす線と重なる）。"""
            year = wareki(born)
            return f":-: {relation}\n{name}\n{year[:year.index('年') + 1]}生"

        tree.set_text(3, 1, box("被相続人", f"**{DECEASED[0]}**", DECEASED[1]))
        tree.set_text(3, 3, box(HEIRS[0][1], HEIRS[0][0], HEIRS[0][2]))
        for k, (name, relation, born, _, _) in enumerate(HEIRS[1:]):
            c = 2 * k
            tree.set_text(6, c, box(relation, name, born))
            tree.set_borders(6, c, 6, c, BORDER_OUTSIDE, THIN)
            # 夫婦の線の中央（B4:D4 の中央）から、子の上へ（VAコネクトと同じ引き方）
            tree.connectors.append(Connector(3, 1, 6, c, DOWN, True, True, THIN, 3, 3, 6, c))
        tree.set_borders(3, 1, 3, 1, BORDER_OUTSIDE, THICK)
        tree.set_borders(3, 3, 3, 3, BORDER_OUTSIDE, THIN)
        tree.connectors.append(Connector(3, 1, 3, 3, RIGHT, False, True, DOUBLE))
        tree.wrap.update((r, c) for r in (3, 6) for c in range(6))
        tree.delete_rows(0, 2)                              # 表題の下に、1行だけ空けて置く

        table = Sheet(name="相続人一覧")
        table.col_widths[:5] = [25.0, 15.0, 35.0, 18.0, 75.0]
        table.title = "相続人一覧"
        rows = [("氏名", "続柄", "生年月日", "相続分", "住所")] + [
            (name, relation, wareki(born), share, address) for name, relation, born, share, address in HEIRS]
        for i, row in enumerate(rows):
            for c, text in enumerate(row):
                table.set_text(i, c, f":-: {text}" if i == 0 else text)
        table.set_borders(0, 0, len(rows) - 1, 4, BORDER_ALL, THIN)
        table.set_borders(0, 0, 0, 4, BORDER_BOTTOM, DOUBLE)
        s.book.sheets.append(table)

        for name, letter in zip((DECEASED[0],) + tuple(h[0] for h in HEIRS), "ＡＢＣＤＥ"):
            s.dictionary.register(name, "人名", letter)
        s.pseudonymize_book()
        s.save(OUT / "相続関係説明図.pdf")


def history_rows(count):
    """架空の預金の取引の行：(日付, 摘要, 出金, 入金, 残高, 備考)。"""
    rows, balance = [], 3000000
    day = datetime.date(2025, 4, 1)
    kinds = (("水道料金", 4820, 0), ("年金", 0, 152300), ("架空花子へ振込", 50000, 0), ("電気料金", 9731, 0),
             ("架空太郎の引出し", 100000, 0), ("利息", 0, 12), ("固定資産税", 35400, 0))
    for k in range(count):
        day += datetime.timedelta(days=5 + k % 4)
        note, out, income = kinds[k % len(kinds)]
        balance += income - out
        rows.append((wareki(day), note, f"{out:,}" if out else "", f"{income:,}" if income else "", f"{balance:,}",
                     "通帳で確認" if k % 6 == 0 else ""))
    return rows


def make_pages_sample():
    """複数ページの例：財産目録（横 2 × 縦 2 ページ）と取引履歴（縦 3 ページ）。見出しの行・列を各ページに繰り返す。
    人名は仮名化する。"""
    with tempfile.TemporaryDirectory() as folder:
        os.environ["VA_TABLE_CONFIG_DIR"] = folder
        from va_table import config, vatb
        from va_table.book import Sheet
        from va_table.sheet_lines import BORDER_ALL, BORDER_BOTTOM, DOUBLE, THIN
        from va_table.session import Session

        def table(sheet, title, header, rows, widths):
            sheet.col_widths[:len(widths)] = [float(w) for w in widths]
            sheet.insert_rows(sheet.rows, max(0, len(rows) + 1 - sheet.rows))
            sheet.title = title
            for c, text in enumerate(header):
                sheet.set_text(0, c, f":-: {text}")
            for r, row in enumerate(rows, start=1):
                for c, text in enumerate(row):
                    sheet.set_text(r, c, text)
            sheet.set_borders(0, 0, len(rows), len(header) - 1, BORDER_ALL, THIN)
            sheet.set_borders(0, 0, 0, len(header) - 1, BORDER_BOTTOM, DOUBLE)

        s = Session(config.AppConfig(vatb_folder=str(OUT)))
        s.doc_id = DOC_ID_PAGES
        s.settings = vatb.Settings("Saiban", "BottomCenter", "Landscape")
        assets = s.book.sheets[0]
        assets.name = "財産目録"
        assets.header = "--: 別紙1"
        kinds = (("土地", "架空市架空町一丁目", "2番3", "宅地", "150.25㎡", "固定資産評価証明書"),
                 ("建物", "架空市架空町一丁目", "2番地3", "居宅", "98.50㎡", "固定資産評価証明書"),
                 ("預金", "架空銀行 架空支店", "普通 1234567", "普通預金", "1口座", "残高証明書"),
                 ("株式", "架空証券 架空支店", "架空商事", "上場株式", "1,000株", "相続開始日の終値"),
                 ("車両", "架空市架空町一丁目", "架空500あ12-34", "普通乗用車", "1台", "査定書"),
                 ("動産", "架空市架空町一丁目", "居宅内", "家財道具", "一式", "簡易な評価"))
        owners = ("架空花子", "架空一郎", "架空二郎", "架空三子")
        rows = []
        for k in range(30):
            kind, place, number, sort, amount, basis = kinds[k % len(kinds)]
            rows.append((str(k + 1), kind, place, number, sort, amount, f"{(k * 137 % 29 + 3) * 100000:,}円", basis,
                         "架空太郎", owners[k % 4], "現物で分割", "遺産分割協議中" if k % 5 == 0 else ""))
        table(assets, "財産目録", ("番号", "種類", "所在・金融機関", "地番・口座", "地目・種別", "数量", "評価額",
                               "評価の根拠", "名義人", "取得する人", "分割の方法", "備考"),
              rows, (12, 18, 55, 40, 30, 22, 35, 48, 28, 28, 34, 45))
        assets.pages_wide = assets.pages_tall = 2
        assets.title_rows, assets.title_cols = (0, 0), (0, 1)   # 列の名前の行と、番号・種類の列を繰り返す

        history = Sheet(name="取引履歴")
        history.header = "--: 別紙2"
        table(history, "取引履歴（架空銀行 普通 1234567）", ("日付", "摘要", "出金", "入金", "残高", "備考"),
              [(d, n, f"--: {o}" if o else "", f"--: {i}" if i else "", f"--: {b}", m)
               for d, n, o, i, b, m in history_rows(49)], (38, 52, 28, 28, 34, 42))
        history.pages_tall = 3
        history.title_rows = (0, 0)                             # 列の名前の行を繰り返す
        s.book.sheets.append(history)

        for name, letter in zip(("架空太郎",) + owners, "ＡＢＣＤＥ"):
            s.dictionary.register(name, "人名", letter)
        s.pseudonymize_book()
        s.save(OUT / "複数ページ.pdf")


def make_large_csv():
    """大きい表（120 行）の CSV。読み込んで、レイアウトの［横］［縦］でページ数を決める練習用。"""
    with open(OUT / "取引履歴_大きい表.csv", "w", encoding="cp932", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(("日付", "摘要", "出金", "入金", "残高", "備考"))
        writer.writerows(history_rows(119))


def make_excel():
    """同じ相続人の一覧と、財産の一覧を、Excel のファイル（.xlsx・.xlsm）にする。数式は入れない（openpyxl で作った数式には
    計算の結果がなく、VA Table で開くと数式の字のままになるため）。"""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, Side

    wb = openpyxl.Workbook()
    wb.properties.creator = wb.properties.lastModifiedBy = "VBAアセット"
    thin, medium = Side(style="thin"), Side(style="medium")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_box = Border(left=thin, right=thin, top=medium, bottom=Side(style="double"))

    def sheet(ws, title, header, rows, widths, formats):
        ws["A1"] = title
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(header))
        ws["A1"].font = Font(bold=True, size=14)
        ws["A1"].alignment = Alignment(horizontal="center")
        for c, text in enumerate(header, start=1):
            cell = ws.cell(3, c, text)
            cell.font, cell.border = Font(bold=True), head_box
            cell.alignment = Alignment(horizontal="center")
        ws.row_dimensions[3].height = 20
        for r, row in enumerate(rows, start=4):
            ws.row_dimensions[r].height = 18
            for c, value in enumerate(row, start=1):
                cell = ws.cell(r, c, value)
                cell.border = box
                if c in formats:
                    cell.number_format = formats[c]
                cell.alignment = Alignment(wrap_text=header[c - 1] in ("住所", "内容"), vertical="center")
        for c, width in enumerate(widths):
            ws.column_dimensions["ABCDE"[c]].width = width
        ws.page_setup.orientation = "landscape"
        ws.oddHeader.right.text = "別紙"

    ws = wb.active
    ws.title = "相続人一覧"
    sheet(ws, "相続人一覧", ("氏名", "続柄", "生年月日", "相続分", "住所"),
          [(name, relation, born, share, address) for name, relation, born, share, address in HEIRS],
          (14, 8, 20, 10, 40), {3: 'ggge"年"m"月"d"日"'})
    sheet(wb.create_sheet("財産一覧"), "財産一覧", ("種類", "内容", "評価額"), ASSETS, (10, 34, 16),
          {3: '"¥"#,##0;"¥"\\-#,##0'})

    xlsx = OUT / "相続人一覧.xlsx"
    wb.save(xlsx)
    # .xlsm は、同じ中身を「マクロを有効にできるブック」の種類にする（マクロは入れない）
    plain = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    macro = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
    with zipfile.ZipFile(xlsx) as zin, zipfile.ZipFile(OUT / "相続人一覧.xlsm", "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info)
            if info.filename == "[Content_Types].xml":
                assert plain.encode() in data
                data = data.replace(plain.encode(), macro.encode())
            zout.writestr(info, data)


def make_text():
    """CSV（Excel の「CSV（コンマ区切り）」と同じ Shift_JIS）と、TSV（UTF-8）。"""
    rows = [("氏名", "続柄", "生年月日", "相続分", "住所")] + [
        (name, relation, wareki(born), share, address) for name, relation, born, share, address in HEIRS]
    with open(OUT / "相続人一覧.csv", "w", encoding="cp932", newline="") as f:
        csv.writer(f).writerows(rows)
    with open(OUT / "相続人一覧.tsv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter="\t").writerows(rows)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    make_pdf_and_vatb()
    make_excel()
    make_text()
    make_pages_sample()
    make_large_csv()
    for path in sorted(OUT.iterdir()):
        print(path.name, path.stat().st_size)
