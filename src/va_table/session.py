"""1つの文書（ブック）の作業（組む・保存・開く・構文ファイル・AI の回答の取り込み）。画面からは独立させる（VA Document の
session.py と同じ考え方）。

・表（self.book）のセルの字は、記号（仮名化した語を置き換えたもの）で持つ。実名の字は、PDF に組むときに記号を元の語に戻して作り、
  ファイルにはしない。手元に残すのは、PDF（実名）と構文ファイル（記号）の2つで、いつも同じ版で保存する。
・辞書・対応表はメモリの中だけに持つ（Dictionary）。開き直したときは、構文ファイルと PDF を突き合わせて作り直す。
・図のデータ（self.images。番号 → images.Picture）も、メモリの中だけに持ち、保存すると PDF の中に入る。開き直したときは、
  PDF から取り出す（構文ファイルには、番号と範囲だけを書く。図は仮名化できないため。2026-12-06 班長指示）。消した図のデータも、
  文書を閉じるまで持っておく（Ctrl+Z で図を戻せるように。番号は使い回さない）。
"""
import hashlib
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import marks, tablefile, vatb
from .book import AREAS, Book
from .doctypes import LANDSCAPE, PORTRAIT
from .layout import auto_row_heights, fit_col_widths, fit_row_heights, layout_sheet
from .pdfimages import read_images
from .pdfwriter import pdf_bytes, read_id, write_pdf
from .pseudonym import Dictionary, NotRegistrable, tokens_in, trim_selection
from .recover import Recovery, rebuild_dictionary


@dataclass
class OpenResult:
    recovery: Recovery = None
    messages: list = field(default_factory=list)
    note: str = ""              # 開いた後に、画面の下に添える知らせ

    @property
    def unresolved(self):
        if self.recovery is None:
            return []
        return list(self.recovery.missing) + [t for t in self.recovery.conflicts if t not in self.recovery.missing]


@dataclass
class LoadedEntries:
    """ほかの表から作り直した仮名化した語（［ファイルから読み込む］）。"""
    pdf_path: Path
    plan: object                # pseudonym.MergePlan
    occurrences: int = 0        # 今の表で、足す語が記号に置き換わる所の数
    unrecovered: int = 0        # 作り直せなかった記号の数


class Session:
    def __init__(self, cfg):
        self.cfg = cfg
        self.new()

    def default_settings(self):
        return vatb.Settings(self.cfg.doc_type, self.cfg.page_number, self.cfg.orientation)

    def new(self):
        self.doc_id = vatb.new_doc_id()
        self.version = 0
        self.settings = self.default_settings()
        self.book = Book()
        self.dictionary = Dictionary()
        self.images = {}                # 図のデータ（番号 → images.Picture）
        prompt = self.cfg.ai_prompt
        self.prompt = None if not prompt or vatb.is_default_prompt(prompt) else prompt
        self.pdf_path = None
        self.vatb_file = None
        self.saved_state = None         # 保存したときの (構文ファイルの表, 実名の表, 設定)
        self._vatb_stamp = None
        self.released = {}              # 仮名化を解除した語・変える前の元の語（保存するときに、構文ファイルに残れば知らせる）
        self._opened_book = None

    # ---------- 状態 ----------

    @property
    def vatb_path(self):
        if self.vatb_file is not None:
            return self.vatb_file
        return Path(self.cfg.vatb_folder) / vatb.file_name(self.doc_id)

    def body(self, book=None):
        """構文ファイルの表の部分（記号入り）。"""
        return vatb.body_text(book or self.book)

    def real_body(self, book=None):
        return self.dictionary.restore(self.body(book))[0]

    def state(self):
        return (self.body(), self.real_body(), replace(self.settings))

    def is_modified(self):
        if self.saved_state is None:
            return not self.book.is_empty()
        return self.state() != self.saved_state

    def is_blank(self):
        return self.pdf_path is None and self.saved_state is None and self.book.is_empty()

    # ---------- 組む ----------

    def real_texts(self, sheet):
        """シートの実名の字（記号を元の語に戻したもの）。鍵は (行, 列)・"header"・"title"・"footer"。"""
        out = {key: self.dictionary.restore(t)[0] for key, t in sheet.cells.items()}
        for key, _ in AREAS:
            if getattr(sheet, key):
                out[key] = self.dictionary.restore(getattr(sheet, key))[0]
        return out

    def layouts(self, highlight=False):
        lays = []
        for k, sheet in enumerate(self.book.sheets):
            texts = self.real_texts(sheet)
            spans = None
            if highlight and self.dictionary.entries:
                spans = {key: [(a, b) for a, b, _ in self.dictionary.spans(marks.plain(t))] for key, t in texts.items()}
            lays.extend(layout_sheet(sheet, texts, self.settings, pseudonym_spans=spans, sheet_index=k))
        return lays

    def preview_pdf(self, highlight=True):
        """プレビュー・印刷の PDF（メモリの中だけ。識別子は入れない）。highlight なら、蛍光ペンと仮名化した語の地の色を付ける。"""
        return pdf_bytes(self.layouts(highlight), self.settings, highlight=highlight, images=self.images)

    def _variants(self, sheet):
        """(行, 列) のセルの字の並び：画面の字（記号）と、PDF の字（実名）。幅・高さは、両方が入る値にする。"""
        def variants(r, c):
            text = sheet.cells[(r, c)]
            return {text, self.dictionary.restore(text)[0]}
        return variants

    def fit_rows(self, sheet, rows):
        """rows の行の高さを、折り返した字・改行した字が入るように広げる（layout.fit_row_heights）。広げた行の数を返す。"""
        return fit_row_heights(sheet, rows, self._variants(sheet))

    def autofit_sizes(self, sheet, axis, lines):
        """列の幅（axis="col"）・行の高さ（"row"）を字に合わせると変わる列・行を {番号: mm} で返す（表は変えない）。"""
        fit, sizes = (fit_col_widths, sheet.col_widths) if axis == "col" else (auto_row_heights, sheet.row_heights)
        return {k: v for k, v in fit(sheet, lines, self._variants(sheet)).items() if sizes[k] != v}

    def fit_all_rows(self):
        """取り込んだ表の、すべてのシートの字のある行を確かめる。広げた行の数を返す。"""
        return sum(self.fit_rows(s, {r for r, _ in s.cells}) for s in self.book.sheets)

    # ---------- 構文ファイル ----------

    def vatb_text(self, version=None):
        return vatb.build(self.doc_id, self.version if version is None else version, self.settings, self.book,
                          self.prompt)

    def rewrite_prompt(self):
        """AI への指示を直したとき、保存してある構文ファイルの指示の部分だけを書き直す（版と表は、保存したときのまま）。"""
        if self.version and self.saved_state is not None and self.vatb_path.exists():
            content = vatb.read_file(self.vatb_path)
            vatb.write_file(self.vatb_path, vatb.build(self.doc_id, self.version, content.settings or self.settings,
                                                       content.book, self.prompt))
            self._vatb_stamp = _stamp(self.vatb_path)

    # ---------- 保存 ----------

    def save(self, pdf_path=None):
        """PDF と構文ファイルを、同じ文書ID・同じ（1つ上げた）版で保存する。"""
        pdf_path = Path(pdf_path or self.pdf_path)
        version = self.version + 1
        data = pdf_bytes(self.layouts(), self.settings, self.doc_id, version, images=self.images)
        write_pdf(data, str(pdf_path))
        vatb.write_file(self.vatb_path, self.vatb_text(version))
        self._vatb_stamp = _stamp(self.vatb_path)
        self.version = version
        self.pdf_path = pdf_path
        self.saved_state = self.state()
        self.cfg.remember_pdf_folder(pdf_path.parent)
        self.cfg.remember_settings(self.settings)

    # ---------- 図 ----------

    def add_image(self, picture):
        """図のデータを足し、番号を返す（その文書で使ったことのある番号の最大＋1。消した図の番号は使い回さない）。"""
        number = max(set(self.images) | self.book.image_numbers() | {0}) + 1
        self.images[number] = picture
        return number

    def missing_images(self):
        """表に置いたのに、データのない図の番号（PDF なしで開いた、構文ファイルの行を写した、など）。"""
        return sorted(self.book.image_numbers() - set(self.images))

    # ---------- 仮名化 ----------

    def pseudonymize_book(self):
        """表の字に実名のまま残る仮名化した語を、記号にする（語を登録した・打った・貼ったとき）。"""
        self.book.map_texts(self.dictionary.pseudonymize)

    def replace_token(self, token, word):
        """表の中の記号 token を word にする（解除したとき・記号を変えたとき）。"""
        self.book.map_texts(lambda t: t.replace(token, word))

    def unregister(self, token):
        e = self.dictionary.find(token)
        if e is None:
            return None
        self.replace_token(e.token, e.word)
        e = self.dictionary.unregister(token)
        self.released[e.word] = None
        return e

    def edit(self, token, word, kind, letters):
        """仮名化した語の元の語と記号を変え、(前の語, 前の記号) を返す。"""
        e = self.dictionary.find(token)
        if e is None:
            raise KeyError(token)
        self.dictionary.check_token(kind, letters, keep=e)
        word = trim_selection(word)
        if word != e.word:
            if word in self.dictionary.entries:
                raise NotRegistrable(f"「{word}」は、すでに {self.dictionary.entries[word].token} として仮名化しています。")
            self.dictionary.check(word)
        old_word = self.dictionary.rename(token, word)
        if old_word != word:
            self.released[old_word] = None
            self.released.pop(word, None)
        old_token = self.dictionary.change_token(word, kind, letters)
        if old_token != e.token:
            self.replace_token(old_token, e.token)
        self.pseudonymize_book()
        return old_word, old_token

    def released_in(self):
        """解除した語・変える前の元の語のうち、構文ファイルに実名のまま残るもの {語: 数}。"""
        body = self.body()
        return {w: body.count(w) for w in self.released if w in body}

    def accept_released(self, words):
        for w in words:
            self.released.pop(w, None)

    # ---------- ほかの表からの読み込み（［ファイルから読み込む］。VA Document と同じ） ----------

    def other_files(self, path):
        """読み込む表の (構文ファイル, PDF) を返す。相手が見つからなければ FileNotFoundError(見つからないほう, 選んだほう)。
        VA Table の PDF でなければ・今の文書そのものなら ValueError。"""
        path = Path(path)
        if path.suffix.lower() == ".pdf":
            pid = read_id(str(path))
            if pid is None:
                raise ValueError("VA Table で作った PDF ではありません。")
            self._check_other(pid[0])
            found = self.find_vatb(pid[0])
            if found is None:
                raise FileNotFoundError("vatb", path)
            return found, path
        content = vatb.read_file(path)
        self._check_other(content.doc_id)
        pdf = self.find_pdf(content.doc_id)
        if pdf is None:
            raise FileNotFoundError("pdf", path)
        return path, pdf

    def _check_other(self, doc_id):
        if doc_id == self.doc_id:
            raise ValueError("選んだファイルは、今開いている表のものです。")

    def entries_from(self, vatb_path, pdf_path):
        """読み込む表の構文ファイルと PDF を突き合わせて仮名化した語を作り直し、今の一覧と比べた LoadedEntries を返す。"""
        content = vatb.read_file(vatb_path)
        self._check_other(content.doc_id)
        d, r = rebuild_dictionary(content, str(pdf_path))
        body = self.real_body()
        known = {e.token for e in self.dictionary.entries.values()}
        unknown = [t for t in dict.fromkeys(tokens_in(self.body())) if t not in known]
        plan = self.dictionary.plan_merge(list(d.entries.values()), unknown)
        added = Dictionary()
        for e in plan.add:
            added.add_known(e.word, e.token)
        return LoadedEntries(Path(pdf_path), plan, len(added.spans(body)), len(set(r.missing) | set(r.conflicts)))

    def merge_entries(self, loaded):
        if loaded.plan.conflicts:
            raise ValueError("食い違いがあるため、読み込めません。")
        self.dictionary.merge(loaded.plan.add)
        return len(loaded.plan.add)

    # ---------- 外での書き換え ----------

    def vatb_changed_outside(self):
        path = self.vatb_path
        if not path.exists():
            return False
        return _stamp(path) != self._vatb_stamp

    def outside_text(self):
        return self.vatb_path.read_bytes().decode("utf-8-sig", errors="replace")

    def outside_stamp(self):
        return _stamp(self.vatb_path) if self.vatb_path.exists() else None

    # ---------- AI の回答の取り込み ----------

    def review_answer(self, answer_text):
        content = vatb.parse_text(answer_text)
        r = vatb.review(content, self.doc_id, self.version, self.book, self.dictionary)
        return content, r

    def apply_answer(self, content):
        """回答の表を、今の表にする（呼ぶ側で、取り込む前の表を Ctrl+Z の記録に入れておく）。"""
        for _, _, text in content.book.all_texts():
            for tok in tokens_in(text):
                self.dictionary.note_used(tok)
        self.book = content.book
        self.pseudonymize_book()

    # ---------- 開く ----------

    def find_vatb(self, doc_id):
        candidate = Path(self.cfg.vatb_folder) / vatb.file_name(doc_id)
        return candidate if candidate.exists() else None

    def find_pdf(self, doc_id):
        """これまでに PDF を保存したフォルダから、文書ID の合う PDF を探す（版がいちばん新しいもの）。"""
        best = None
        for folder in self.cfg.pdf_folders:
            try:
                candidates = list(Path(folder).glob("*.pdf"))
            except OSError:
                continue
            for p in candidates:
                try:
                    pid = read_id(str(p))
                except Exception:
                    continue
                if pid and pid[0] == doc_id and (best is None or pid[1] > best[1]):
                    best = (p, pid[1])
        return best[0] if best else None

    def open_vatb(self, path, pdf_path=None):
        """構文ファイルを開く。pdf_path が None なら探し、False なら PDF なしで開く（記号は利用者に尋ねる）。
        PDF が見つからないときは FileNotFoundError（画面で利用者に PDF を選んでもらう）。"""
        content = vatb.read_file(path)
        if pdf_path is None:
            pdf_path = self.find_pdf(content.doc_id)
            if pdf_path is None:
                raise FileNotFoundError(content.doc_id)
        messages = []
        if pdf_path:
            d, r = rebuild_dictionary(content, str(pdf_path))
            pdf_version = read_id(str(pdf_path))[1]
        else:
            d = Dictionary()
            used = []
            for _, _, text in content.book.all_texts():
                used += tokens_in(text)
            r = Recovery(missing=list(dict.fromkeys(used)))
            for tok in r.missing:
                d.note_used(tok)
            pdf_version = 0
        if pdf_path and pdf_version != content.version:
            messages.append(f"構文ファイル（版 {content.version}）と PDF（版 {pdf_version}）の版が違います。"
                            "変わっていないセルから、記号の元の語を求めました。")
        elif pdf_path and not r.exact:
            messages.append("構文ファイルが、PDF を保存した後に直されています。変わっていないセルから、記号の元の語を求めました。")
        if content.unknown:
            messages.append(f"構文ファイルの、読めなかった行 {len(content.unknown)} 行を除きました（最初の行：{content.unknown[0][:40]}）。")
        self.new()
        self.doc_id = content.doc_id
        self.version = max(content.version, pdf_version)
        if content.settings is not None:
            self.settings = content.settings
        self.dictionary = d
        self.book = content.book
        self.images = read_images(str(pdf_path)) if pdf_path else {}
        messages += self._image_messages(bool(pdf_path))
        self.pdf_path = Path(pdf_path) if pdf_path else None
        self.vatb_file = Path(path)
        self._vatb_stamp = _stamp(path)
        if pdf_path and r.exact and pdf_version == content.version and not content.unknown:
            self.saved_state = self.state()
        return OpenResult(r, messages)

    def _image_messages(self, with_pdf):
        """開いたときの、図についての知らせ。"""
        out = []
        missing = self.missing_images()
        if missing and not with_pdf:
            out.append("PDF なしで開いたので、図は戻りません（プレビューでは、図の範囲に枠だけを出します）：図 "
                       + "・".join(map(str, missing[:10])))
        elif missing:
            out.append("構文ファイルにある図のデータが、PDF にありません（プレビューでは、図の範囲に枠だけを出します）：図 "
                       + "・".join(map(str, missing[:10])))
        extra = sorted(set(self.images) - self.book.image_numbers())
        if extra:
            out.append("PDF にある図が、構文ファイルにありません（このまま保存すると、PDF から消えます）：図 "
                       + "・".join(map(str, extra[:10])))
        return out

    def resolve(self, answers):
        """利用者が答えた記号の元の語（{記号: 語}。空の語は記号のまま）を辞書に入れる。"""
        for tok, word in answers.items():
            word = word.strip()
            if word:
                self.dictionary.add_known(word, tok)

    def open_table(self, path):
        """CSV・TSV を開く（2026-11-29 班長指示。tablefile.py）。新しい文書として開き（開いたファイルは書き換えない）、保存すると
        PDF と構文ファイルを作る。文書の設定は、この PC の既定のまま。

        シートの名前は、ファイルの名前にしない（シートの名前は構文ファイルに書くので、実名の入ったファイル名が AI に渡るため）。
        読めないファイルのときは、今の文書を変えない。
        """
        rows = tablefile.read_rows(path)
        self.new()
        sheet = self.book.sheets[0]
        height, width = len(rows), max(len(row) for row in rows)
        sheet.insert_rows(sheet.rows, max(0, height - sheet.rows))
        sheet.insert_cols(sheet.cols, max(0, width - sheet.cols))
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                sheet.set_text(r, c, text)
        grown = self.fit_all_rows()
        note = f"（{height} 行 × {width} 列）。保存すると、PDF と構文ファイルを作ります（開いたファイルは書き換えません）。"
        if grown:
            note += f"字が入るように、行の高さを {grown} 行広げました。"
        return OpenResult(note=note)

    def open_excel(self, path):
        """Excel のファイル（.xlsx・.xlsm）を開く（2026-11-29 班長指示。excelfile.py）。新しい文書として開き（開いたファイルは
        書き換えない）、用紙の向きは最初のシートに合わせる。読めないファイルのときは、今の文書を変えない。"""
        from .excelfile import read_book
        imported = read_book(path)
        self.new()
        self.book = imported.book
        self.settings = replace(self.settings, orientation=LANDSCAPE if imported.landscape else PORTRAIT)
        message = ("Excel のファイルから、字・列の幅・行の高さ・罫線などを取り込みました。元のファイルと見比べて、確かめてください。"
                   "保存すると、PDF と構文ファイルを作ります（開いたファイルは書き換えません）。")
        renamed = [(s.name, old) for s, old in zip(self.book.sheets, imported.names) if s.name != old]
        if renamed:
            message += ("\n\nシートの名前は付け直しました（名前は構文ファイルに書くので、AI に渡るため）："
                        + "、".join(f"{new}（元は「{old}」）" for new, old in renamed[:10]))
        lines = imported.report.lines()
        grown = self.fit_all_rows()
        if grown:
            lines.append(f"折り返した字・改行した字が入るように、行の高さを {grown} 行広げました。")
        if lines:
            message += "\n\n" + "\n".join("・" + line for line in lines)
        return OpenResult(messages=[message], note=f"（シート {len(self.book.sheets)} 枚）。")

    def open_pdf(self, path):
        """PDF を開く。VA Table の PDF で、構文ファイルが見つかれば、それを開く。見つからなければ ValueError。"""
        pid = read_id(str(path))
        if pid is None:
            raise ValueError("VA Table で作った PDF ではありません。")
        found = self.find_vatb(pid[0])
        if found is None:
            raise FileNotFoundError(pid[0])
        return self.open_vatb(found, path)


def _stamp(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
