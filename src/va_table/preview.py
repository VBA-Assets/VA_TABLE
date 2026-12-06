"""プレビュー（組んだ PDF の、今のシートのページ。app.MainWindow の部品。mixin。VA Document の preview.py にあたる）。"""
import io
import time
import tkinter as tk
from tkinter import ttk

from . import config, printing, theme
from .pdfwriter import pdf_bytes

REFRESH_DELAY_MS = 500
REFRESH_DELAY_MAX_MS = 2000      # 作り直しに時間のかかる大きい表では、この長さまで、手が止まるのを待つ
PREVIEW_DEFAULT_WIDTH = 420


def _png(image):
    """Pillow の画像を PNG のバイト列にする（Tk の PhotoImage に渡す。画面に出すだけなので、圧縮は軽くする）。"""
    buf = io.BytesIO()
    image.save(buf, "PNG", compress_level=1)
    return buf.getvalue()


class PreviewMixin:
    def _build_preview(self, pane):
        """プレビュー（PDF の名前・［印刷］・ページの番号と、今のシートのページ）。"""
        self._preview_row = row = ttk.Frame(pane)
        row.pack(fill="x")
        self.page_label = ttk.Label(row, style="Note.TLabel", anchor="e", padding=(0, 0, 0, 4))
        self.page_label.pack(side="right")
        self.pdf_name_label = ttk.Label(row, style="Note.TLabel", anchor="w", padding=(0, 0, 0, 4))
        self.pdf_name_label.pack(side="left")
        self.print_button = ttk.Button(row, text="印刷", style="Small.TButton", command=self.on_print,
                                       state="normal" if printing.available() else "disabled")
        self.print_button.pack(side="left", padx=(8, 0), pady=(0, 4))
        holder = ttk.Frame(pane)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, yscrollincrement=20)
        bar = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        # 送ったら、見えてきたページを画像にする（_render_visible_pages）
        self.canvas.configure(yscrollcommand=lambda first, last: (bar.set(first, last),
                                                                 self.after_idle(self._render_visible_pages)))
        bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._draw_preview())
        self.canvas.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-3 if e.delta > 0 else 3, "units"))
        # プレビューをクリックすると、そのセルを表で選ぶ
        self.canvas.bind("<Button-1>", self.on_preview_click)

    # ======================================================================
    # プレビュー
    # ======================================================================

    def refresh(self, delay=False):
        if self._refresh_job is not None:
            self.after_cancel(self._refresh_job)
            self._refresh_job = None
        if delay:
            # 作り直しに時間のかかった表ほど、手が止まるのを長く待つ
            wait = max(REFRESH_DELAY_MS, min(REFRESH_DELAY_MAX_MS, int(self.__dict__.get("_preview_seconds", 0) * 1000)))
            self._refresh_job = self.after(wait, self._delayed_refresh)
            return
        started = time.perf_counter()
        self._render_preview()
        self._preview_seconds = time.perf_counter() - started

    def _delayed_refresh(self):
        self._refresh_job = None
        if self.grid.editor is not None:
            self.refresh(delay=True)        # セルに字を打っている間は、作り直さない（打つのが止まるため）
        else:
            self.refresh()

    def _render_preview(self):
        """組んだ PDF を作り直し、今のシートのページを出す（プレビューを隠しているときは作らない）。"""
        if not self.preview_var.get():
            return
        from .pdfpages import PdfPages
        try:
            lays = self.session.layouts(highlight=True)
            data = pdf_bytes(lays, self.session.settings, highlight=True, images=self.session.images)
        except Exception as e:
            self.errors.record(e, "プレビュー")
            self.status.configure(text="プレビューを作れませんでした。［ヘルプ］→［診断情報をコピー］の内容を添えて、ご連絡ください。")
            return
        if self._preview_doc is not None:
            self._preview_doc.close()
        self._preview_doc = PdfPages(data)
        self._preview_layouts = lays
        self._draw_preview()

    def _draw_preview(self):
        """今のシートのページを、表を分けた形に並べて出す（横のページは右へ、縦のページは下へ）。横のページがすべて欄の幅に
        入り、1ページが欄の高さに入る大きさにする。下に続くときは、スクロールして見る。画像にするのは、見えているページだけ
        とする（ページの多い表でも重くならないように。VA Document の確認表示と同じ。2026-11-29 班長指示）。"""
        c = self.canvas
        c.delete("all")
        self._preview_images, self._preview_places, self._preview_pixels = {}, [], {}
        doc = self._preview_doc
        lays = getattr(self, "_preview_layouts", None)
        if doc is None or not lays:
            return
        pages = [k for k, lay in enumerate(lays) if lay.sheet_index == self.sheet_index and k < len(doc)]
        if not pages:
            return
        across = sorted({lays[k].col_range for k in pages})
        down = sorted({lays[k].row_range for k in pages})
        page_w, page_h = doc.size(pages[0])
        cw, ch = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        pad = 10
        zoom = min((cw - pad * (len(across) + 1)) / (len(across) * page_w), (ch - 2 * pad) / page_h)
        zoom = max(zoom, 0.05)
        bottom = 0
        width, height = max(1, round(page_w * zoom)), max(1, round(page_h * zoom))
        total = len(across) * width + (len(across) - 1) * pad
        for k in pages:
            col, row = across.index(lays[k].col_range), down.index(lays[k].row_range)
            x0 = max(pad, (cw - total) // 2) + col * (width + pad)
            y0 = pad + row * (height + pad)
            c.create_rectangle(x0 - 1, y0 - 1, x0 + width, y0 + height, outline=theme.BORDER, fill=theme.FIELD_BG)
            self._preview_places.append((x0, y0, width, height, zoom, k))
            bottom = max(bottom, y0 + height + pad)
        c.configure(scrollregion=(0, 0, cw, max(ch, bottom)))
        if self.sheet_index != getattr(self, "_preview_sheet", None):
            self._preview_sheet = self.sheet_index
            c.yview_moveto(0)
        first, last = pages[0] + 1, pages[-1] + 1
        number = f"{first}" if first == last else f"{first}〜{last}"
        self.page_label.configure(text=f"{number} / {len(doc)} ページ")
        self._render_visible_pages()

    def _render_visible_pages(self, draw_row=True):
        """プレビューの、見えているページ（とその前後1ページ分の高さ）を画像にする。画像にしたページは、そのままにする。
        新しく画像にしたページがあれば、現在行の帯を描き直す（draw_row。帯はページの画像から切り出すため）。"""
        c, doc = self.canvas, self._preview_doc
        places = getattr(self, "_preview_places", [])
        if doc is None or not places:
            return
        height = c.winfo_height() if c.winfo_height() > 1 else self.winfo_screenheight()
        top = c.canvasy(0)
        rendered = False
        for x0, y0, w, h, zoom, k in places:
            if k in self._preview_images or k >= len(doc) or y0 + h < top - h or y0 > top + height + h:
                continue
            self._preview_pixels[k] = doc.render(k, zoom).image()
            self._preview_images[k] = tk.PhotoImage(data=_png(self._preview_pixels[k]))
            c.create_image(x0, y0, image=self._preview_images[k], anchor="nw")
            rendered = True
        if rendered and draw_row:
            self._draw_current_row()

    def _current_row_bands(self):
        """表のカーソルのある行を置いた所の [(ページ, 左, 上, 右, 下)]（ページの番号と、ポイント。ページの上から）。横に分けた
        ページのそれぞれと、各ページに繰り返す見出しの行にも付ける。字・罫線・コネクタのないシートでは付けない。
        帯の幅は、本文の左の余白から右の余白まで（表の現在行が行の全体に付くのと合わせる。2026-12-02 班長指摘）。"""
        lays = getattr(self, "_preview_layouts", None)
        if not self.preview_var.get() or not lays or not self.current_sheet.has_content():
            return []
        r = self.grid.cursor[0]
        bands = []
        for place in getattr(self, "_preview_places", []):
            k = place[5]
            for part in lays[k].parts():
                (r1, r2), (c1, c2) = part.row_range, part.col_range
                if r1 <= r < r2 and c1 < c2:
                    s = part.sheet
                    band = (place, part.margins[2], part.y(s.row_y(r)), part.page_w - part.margins[3],
                            part.y(s.row_y(r + 1)))
                    if band not in bands:       # 横に繰り返す見出しの列の部分は、同じ帯になる
                        bands.append(band)
        return bands

    def _draw_current_row(self, scroll=False):
        """表のカーソルのある行を、プレビューでも薄い灰色の地にする（表の現在行と同じ色。VA Document のプレビューの現在行と
        同じ作り：ページの画像から行の帯を切り出し、灰色を掛け合わせた画像を上に重ねる。字・蛍光ペン・仮名化した語の色は、
        そのまま見える。2026-12-02 班長指示）。帯は本文の幅（左右の余白の間）とする。scroll なら、帯が1つも
        見えていないときに、最初の帯が上から3分の1の高さに来るように送る（VA Document と同じ）。"""
        from PIL import Image, ImageChops
        c = self.canvas
        c.delete("currow")
        self._current_row_images = []
        bands = self._current_row_bands()
        if not bands:
            return
        if scroll:
            view_top, view_h = c.canvasy(0), c.winfo_height()
            spans = [(y0 + top * zoom, y0 + bottom * zoom) for (_, y0, _, _, zoom, _), _, top, _, bottom in bands]
            if not any(a < view_top + view_h and b > view_top for a, b in spans):
                total = float(c.cget("scrollregion").split()[3] or 1)
                c.yview_moveto(max(0.0, (spans[0][0] - view_h / 3) / total))
                self._render_visible_pages(draw_row=False)
        for (x0, y0, _, _, zoom, k), left, top, right, bottom in bands:
            page = self._preview_pixels.get(k)
            if page is None:            # まだ画像にしていないページ（画像にしたときに描く）
                continue
            box = (max(0, round(left * zoom)), max(0, round(top * zoom)),
                   min(page.width, round(right * zoom)), min(page.height, max(round(top * zoom) + 1, round(bottom * zoom))))
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            band = page.crop(box)
            # 白は灰色に、字の黒は黒のままになる（掛け合わせ）
            image = tk.PhotoImage(data=_png(ImageChops.multiply(band, Image.new(band.mode, band.size, theme.CURRENT_LINE_BG))))
            self._current_row_images.append(image)
            c.create_image(x0 + box[0], y0 + box[1], image=image, anchor="nw", tags="currow")

    def on_preview_click(self, event):
        lays = getattr(self, "_preview_layouts", None)
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        for x0, y0, w, h, zoom, k in getattr(self, "_preview_places", []):
            if lays and k < len(lays) and x0 <= x < x0 + w and y0 <= y < y0 + h:
                cell = lays[k].cell_at((x - x0) / zoom, (y - y0) / zoom)
                if cell is not None:
                    self.grid.select(*cell)
                    self.grid.body.focus_set()
                return

    def on_toggle_preview(self):
        show = bool(self.preview_var.get())
        self.cfg.preview_visible = show
        config.save(self.cfg)
        panes = [str(p) for p in self.panes.panes()]
        if show and str(self._preview_pane) not in panes:
            self.panes.add(self._preview_pane, before=self._work_pane, width=self.cfg.preview_width or PREVIEW_DEFAULT_WIDTH,
                           minsize=200, stretch="never")
            self.refresh()
        elif not show and str(self._preview_pane) in panes:
            self._remember_preview_width()
            self.panes.forget(self._preview_pane)

    def _remember_preview_width(self):
        try:
            if str(self._preview_pane) in [str(p) for p in self.panes.panes()]:
                self.cfg.preview_width = self._preview_pane.winfo_width()
        except tk.TclError:
            pass
