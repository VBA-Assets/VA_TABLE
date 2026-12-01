"""VA Table：実名を AI に渡さずに、表（家系図・一覧表など）を作り、シートごとに PDF のページにする Python のツール。

VA Document（文書）と同じ作り（仮名化・構文ファイル・PDF）で、エディターを表に、アウトラインをシートにしたもの。
"""

# 版はここの1か所に持つ（標準 02「版」）。9 の次は A（"2.A.0"）。表示は VERSION_LABEL（Ver100）を使う
__version__ = "1.0.1"
VERSION_LABEL = "Ver" + __version__.replace(".", "")

APP_NAME = "VA Table"                       # ツールの名前（題名・メッセージ・「について」はここから作る）
FILE_STEM = "VA_Table"                      # exe・zip・マニュアルの名前に使う形
ABOUT_LINE = "実名を AI に渡さずに、家系図などの表を作り、PDF にする"   # 「について」の1行の説明
APP_USER_MODEL_ID = "VBAAssets.VATable.Source"
