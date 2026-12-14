# VA Table

> **VA Table は、VA Document Ver500（2026年12月15日）に統合しました。** このリポジトリの更新は、Ver130 で終わりです。新しい版は [VBA-Assets/VA_DOCUMENT](https://github.com/VBA-Assets/VA_DOCUMENT) にあります。VA Document では、1つの文書に、文章のシートと表のシートを並べられます。VA Table の構文ファイル（.vatb）は、VA Document では開けません。

実名を AI に渡さずに、家系図・一覧表などの表を作り、シートごとに PDF にするツールです。

- Excel のようなセルの表に字を入れ、列の幅・行の高さ・罫線を整え、家系図の線（コネクタ）を引けます。
- 名前などを記号（〔人名Ａ〕など）に置き換えた構文ファイル（.vatb）を AI に渡し、回答を取り込むと、実名に戻ります。
- PDF は、文書の種類（裁判所提出書類など）の余白とページ番号で組みます。ページの向き（縦・横）と、シートごとに横・縦それぞれ何ページに分けるかを選べます。複数ページの表は、見出しの行・列を各ページに繰り返せます（表の右クリック）。見出しの行の▼で、並べ替えとフィルタができます（フィルタは画面だけで、PDF にはすべての行が出ます）。
- Excel（.xlsx・.xlsm。図形の線は除きます）・CSV・TSV を開いて、表にできます（開いたファイルは書き換えません）。
- 外部と通信しません。

## 使い方

`VA_Table.exe` をダブルクリックします。詳しくは、`マニュアル\` の操作マニュアルをご覧ください。

## ソースから動かす（Windows・Mac）

```
pip install -r requirements.txt
python main.py
```

試験：`python -m pytest`

## ライセンス

MIT License（`LICENSE`）。使っている部品のライセンスは `THIRD_PARTY_NOTICES.txt` をご覧ください。

VBAアセット（vba-assets.net）
