"""図（写真など）を PDF に入れる・取り出す（pdfwriter.py から分けた。2026-12-06 班長指示〔検討_図の挿入.md〕。作りは
VA Document の pdfwriter.py の画像と同じ〔pypdf だけで入れ・取り出す〕）。

・図は、ページの字・罫線の下に敷く（図の範囲のほかのセルの字・罫線は、図に重なる。2026-12-06 班長決定。図の記号のあるセルの字は、
  図の上下左右に置くので重ならない。2026-12-13 班長指示）。reportlab で描いたページの中身の前に、図を描く
  命令を足す（insert_images）。
・図のデータは、画像の辞書に番号の目印 /VATBImage を1つ入れて PDF の中に持つ（構文ファイルには、番号と大きさだけを書く）。
  開き直すときは、この番号で、セルの字の [IMAGE 1] の記号と結び直す（read_images）。
・図のデータがない番号は、プレビューだけ、範囲に灰色の枠と対角線を描く（draw_missing。字は描かない。突き合わせを乱さないため）。
"""
import io
import zlib

from PIL import Image
from pypdf import PdfReader
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, StreamObject

from . import marks
from .book import fit_picture
from .images import Picture

IMAGE_KEY = "VATBImage"         # 図の辞書に入れる、図の番号の目印
MISSING_COLOR = (0.6, 0.6, 0.6)  # データのない図の枠（プレビューだけ）


def placements(lay, images):
    """ページに置く図の [(番号, 図の (左, 上, 右, 下), 切る範囲 (左, 上, 右, 下) か None)]（ポイント。ページの上から）。
    複数ページのシートでは、図の範囲のうち、そのページ（と繰り返す見出しの部分）に入る所だけを出す（コネクタと同じく、
    部分の範囲で切る）。"""
    s, out = lay.sheet, []
    for d in s.images:
        pic = images.get(d[4])
        for part in lay.parts():
            (r1, r2), (c1, c2) = part.row_range, part.col_range
            if not (d[0] < r2 and r1 <= d[2] and d[1] < c2 and c1 <= d[3]):
                continue
            box = lay.pictures.get(d[:2]) or s.range_box(*d[:4])       # 字の上下左右の残り（textlayout.arrange）
            if pic:
                box = fit_picture(box, *pic.size, slack=marks.slack(s.text(*d[:2])))     # 図も、セルの配置に従う
            out.append((d[4], (part.x(box[0]), part.y(box[1]), part.x(box[2]), part.y(box[3])), part.region))
    return out


def _clip_ops(clip, page_h):
    if clip is None:
        return ""
    x0, y0, x1, y1 = clip
    return f"{_num(x0)} {_num(page_h - y1)} {_num(x1 - x0)} {_num(y1 - y0)} re W n "


def draw_missing(c, lay, missing):
    """図のデータがない番号の範囲に、灰色の枠と対角線を描く（プレビューだけ。字は描かない：PDF の字の並びに入れず、
    突き合わせ〔recover.py〕を乱さないため）。"""
    items = [(box, clip) for n, box, clip in placements(lay, {}) if n in missing]
    for (x0, y0, x1, y1), clip in items:
        c.saveState()
        if clip:
            p = c.beginPath()
            p.rect(clip[0], lay.page_h - clip[3], clip[2] - clip[0], clip[3] - clip[1])
            c.clipPath(p, stroke=0, fill=0)
        c.setStrokeColorRGB(*MISSING_COLOR)
        c.setLineWidth(0.5)
        c.setDash([])
        y0, y1 = lay.page_h - y0, lay.page_h - y1
        c.rect(x0, y1, x1 - x0, y0 - y1, stroke=1, fill=0)
        c.line(x0, y0, x1, y1)
        c.line(x0, y1, x1, y0)
        c.restoreState()


def _image_object(pic):
    """Picture を画像の辞書（ストリーム）にする。JPEG はバイトのまま（DCTDecode）入れ、ほかは画素を Flate で入れる
    （images.py で、色は RGB か灰色、透過なしにしてある）。VA Document と同じ。"""
    with Image.open(io.BytesIO(pic.data)) as im:
        jpeg = im.format == "JPEG"
        gray = im.mode == "L"
        if not jpeg:
            raw = im.convert("L" if gray else "RGB").tobytes()
        width, height = im.size
    s = StreamObject()
    s._data = pic.data if jpeg else zlib.compress(raw, 9)
    s.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(width), NameObject("/Height"): NumberObject(height),
        NameObject("/ColorSpace"): NameObject("/DeviceGray" if gray else "/DeviceRGB"),
        NameObject("/BitsPerComponent"): NumberObject(8),
        NameObject("/Filter"): NameObject("/DCTDecode" if jpeg else "/FlateDecode"),
    })
    return s


def _num(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def insert_images(writer, layouts, images):
    """図を所定の位置に、ページの字・罫線の下に入れ、画像の辞書に番号の目印（/VATBImage）を入れる。同じ番号の図を2か所に
    置いたとき（複数ページで繰り返す見出しの中の図など）は、同じ図を1つだけ入れて、どこからも使う。中身が同じ図を別の番号で
    入れたときも1つにまとめ、目印は番号の配列（[1 2]）にする（VA Document と同じ）。"""
    refs, numbers, by_data = {}, {}, {}
    for page, lay in zip(writer.pages, layouts):
        ops = []
        xo = None
        for n, (x0, y0, x1, y1), clip in placements(lay, images):
            pic = images.get(n)
            if pic is None:
                continue
            if n not in refs:
                ref = by_data.get(pic.data)
                if ref is None:
                    ref = by_data[pic.data] = writer._add_object(_image_object(pic))
                refs[n] = ref
                numbers.setdefault(ref.idnum, (ref, []))[1].append(n)
            if xo is None:
                res = DictionaryObject(page["/Resources"].get_object())     # ほかのページと共有していても、このページだけ
                xo = DictionaryObject(res.get("/XObject", DictionaryObject()).get_object())
            name = f"/VATBImg{refs[n].idnum}"
            xo[NameObject(name)] = refs[n]
            ops.append(f"q {_clip_ops(clip, lay.page_h)}{_num(x1 - x0)} 0 0 {_num(y1 - y0)} {_num(x0)} "
                       f"{_num(lay.page_h - y1)} cm {name} Do Q")
        if not ops:
            continue
        res[NameObject("/XObject")] = xo
        page[NameObject("/Resources")] = res
        content = DecodedStreamObject()
        # 図を先に描き、ページの字・罫線を、その上に重ねる
        content.set_data("\n".join(ops).encode("ascii") + b"\nq\n" + page.get_contents().get_data() + b"\nQ\n")
        page[NameObject("/Contents")] = writer._add_object(content)
    for ref, ns in numbers.values():
        ref.get_object()[NameObject("/" + IMAGE_KEY)] = (
            NumberObject(ns[0]) if len(ns) == 1 else ArrayObject(NumberObject(n) for n in ns))


def read_images(path):
    """VA Table の PDF から、番号の目印（/VATBImage）のある図を取り出し、{番号: Picture} を返す。取り出したデータは作り直さない
    （JPEG を保存のたびに作り直すと、画質が落ちていくため。入れるときに付加情報を除いてある）。VA Document と同じ。"""
    out, seen = {}, set()
    for page in PdfReader(str(path)).pages:
        res = page.get("/Resources")
        xo = res.get_object().get("/XObject") if res is not None else None
        if not xo:
            continue
        for ref in xo.get_object().values():
            try:
                obj = ref.get_object()
                key = getattr(ref, "idnum", id(obj))
                if key in seen or obj.get("/Subtype") != "/Image" or "/" + IMAGE_KEY not in obj:
                    continue
                seen.add(key)
                val = obj["/" + IMAGE_KEY]
                ns = [int(v) for v in val] if isinstance(val, ArrayObject) else [int(val)]
                if obj.get("/Filter") == "/DCTDecode":
                    data = obj._data                # JPEG のバイトのまま
                else:
                    buf = io.BytesIO()
                    obj.decode_as_image().save(buf, "PNG")
                    data = buf.getvalue()
                pic = Picture(data, int(obj["/Width"]), int(obj["/Height"]))
            except Exception:       # 読めない図は飛ばす
                continue
            for n in ns:
                out.setdefault(n, pic)
    return out
