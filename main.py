"""VA Table を起動する（python main.py）。PyInstaller の入口でもある。

ソースから動かすときに、src の下のパッケージ（va_table）を読めるよう、src を読み込む場所に足してから起動する
（ほかのツールの main.py と同じ形。2026-11-19、足していなかったため、README のとおり起動すると止まっていた）。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from va_table.app import main  # noqa: E402

if __name__ == "__main__":
    main()
