"""Advanced editing operations for PDFediting 0.4."""
import math
from pathlib import Path
import pymupdf as pdf
from pdf_engine import font_name

def spans_at(page, point):
    found=[]
    for block in page.get_text("dict", flags=pdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines", []):
            if tuple(line.get("dir", ())) != (1.0,0.0):
                continue
            for span in line["spans"]:
                if pdf.Rect(span["bbox"]).contains(point):
                    found.append(span)
    return sorted(found,key=lambda s:pdf.Rect(s["bbox"]).get_area())

def text_font(text, fontfile=None):
    if fontfile:
        return pdf.Font(fontfile=fontfile)
    return pdf.Font(font_name(text))

def add_text(page, rect, text, size, color, fontfile=None, align=0, rotate=0):
    args={"fontname":"custom"+str(abs(hash(str(fontfile)))) if fontfile else font_name(text)}
    if fontfile:
        args["fontfile"]=str(fontfile)
    if page.insert_textbox(rect,text,fontsize=size,color=color,align=align,rotate=rotate,**args)<0:
        raise ValueError("文字が範囲に収まりません。範囲を広げるか文字サイズを小さくしてください。")

def edit_span(page, span, text, origin=None, size=None, color=None, fontfile=None):
    """Replace a horizontal span without removing pictures or vector drawings."""
    size=float(size if size is not None else span["size"])
    origin=pdf.Point(origin if origin is not None else span["origin"])
    color=color if color is not None else tuple(((span["color"]>>shift)&255)/255 for shift in (16,8,0))
    rect=pdf.Rect(span["bbox"])
    if "\n" in text or "\r" in text:
        raise ValueError("既存文字の編集は1行単位です。")
    font=text_font(text,fontfile)
    if fontfile and any(not font.has_glyph(ord(c)) for c in text if not c.isspace()):
        raise ValueError("選んだフォントに使用できない文字があります。")
    bounds=page.rect*page.derotation_matrix
    dest=pdf.Rect(origin.x,origin.y-size,origin.x+font.text_length(text,fontsize=size),origin.y+size*.25)
    if text and not bounds.contains(dest):
        raise ValueError("編集後の文字がページ外に出ます。")
    page.add_redact_annot(rect,fill=False,cross_out=False)
    page.apply_redactions(images=0,graphics=0,text=0)
    if text:
        # TextWriter supports embedded font files and mixed Unicode text.
        writer=pdf.TextWriter(bounds)
        writer.append(origin,text,font=font,fontsize=size)
        writer.write_text(page,color=color)

def image_at(page, point):
    items=[i for i in page.get_image_info(xrefs=True) if pdf.Rect(i["bbox"]).contains(point)]
    if not items:
        raise ValueError("画像をクリックしてください。")
    item=min(items,key=lambda i:pdf.Rect(i["bbox"]).get_area())
    a,b,c,d,e,f=item["transform"]
    if not item.get("xref") or abs(b)>0.001 or abs(c)>0.001 or a<=0 or d<=0:
        raise ValueError("回転・反転・インライン画像は直接編集できません。")
    old=pdf.Rect(item["bbox"])
    for other in page.get_image_info(xrefs=True):
        if other["number"]!=item["number"] and (old & pdf.Rect(other["bbox"])).get_area()>0.1:
            raise ValueError("重なった画像は安全に分離できません。")
    return item

def image_bytes(doc, xref):
    info=doc.extract_image(xref)
    if not info:
        raise ValueError("画像を抽出できません。")
    if info.get("smask"):
        base=pdf.Pixmap(doc,xref)
        mask=pdf.Pixmap(doc,info["smask"])
        if base.alpha:
            base=pdf.Pixmap(base,0)
        combined=pdf.Pixmap(base,mask)
        if combined.colorspace and combined.colorspace.n>3:
            combined=pdf.Pixmap(pdf.csRGB,combined)
        return combined.tobytes("png")
    return info["image"]

def edit_image(page, item, dest, replacement=None):
    old=pdf.Rect(item["bbox"])
    dest=pdf.Rect(dest)
    if dest.is_empty or not (page.rect*page.derotation_matrix).contains(dest):
        raise ValueError("画像の配置範囲がページ外です。")
    data=image_bytes(page.parent,item["xref"]) if replacement is None else Path(replacement).read_bytes()
    # Modify only the selected occurrence (not all instances of the image xref).
    page.add_redact_annot(old,fill=False,cross_out=False)
    page.apply_redactions(images=2,graphics=0,text=1)
    page.insert_image(dest,stream=data,keep_proportion=True,overlay=True)
    # get_image_info(xrefs=True) caches the pre-edit locations on a Page.
    # Invalidate that cache so repeated selection sees the moved image.
    if hasattr(page, "_image_info"):
        page._image_info=None

def stamp_pages(doc, indices, template, position, size, color, fontfile=None):
    for i in indices:
        p=doc[i]
        text=template.replace("{page}",str(i+1)).replace("{total}",str(doc.page_count))
        h=max(size*2.6,28)
        view=p.rect
        if view.width<50 or view.height<h+20:
            raise ValueError("ページが小さすぎます。")
        top=position.startswith("上")
        r=pdf.Rect(20,8 if top else view.height-h-8,view.width-20,8+h if top else view.height-8)
        align=0 if position.endswith("左") else 2 if position.endswith("右") else 1
        add_text(p,r*p.derotation_matrix,text,size,color,fontfile,align,p.rotation)

def equation_png(expression, size, color):
    import io
    from matplotlib.mathtext import math_to_image
    from matplotlib.font_manager import FontProperties
    out=io.BytesIO()
    expr=expression.strip()
    if not expr:
        raise ValueError("数式が空です。")
    if not expr.startswith("$"):
        expr="$"+expr+"$"
    math_to_image(expr,out,prop=FontProperties(size=size),dpi=300,format="png",
                  color=(0,0,0))
    # Make white background transparent, retaining antialiased glyphs.
    from PIL import Image
    import numpy as np
    im=Image.open(out).convert("RGBA")
    arr=np.array(im)
    rgb=np.array([round(v*255) for v in color],dtype="uint8")
    alpha=255-arr[:,:,0]
    if np.any(arr[:,:,3]<255):
        alpha=arr[:,:,3].copy()
    arr[:,:,:3]=rgb
    arr[:,:,3]=alpha
    buf=io.BytesIO()
    Image.fromarray(arr).save(buf,format="PNG")
    return buf.getvalue()
