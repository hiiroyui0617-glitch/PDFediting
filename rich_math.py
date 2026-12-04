"""Rich text and editable vector equation rendering for PDFediting."""
import io
import base64
import json
import re
import pymupdf as pdf
from PySide6.QtCore import QBuffer,QByteArray,QIODevice,QSizeF,QMarginsF,Qt
from PySide6.QtGui import QPdfWriter,QPageSize,QPageLayout,QPainter,QTextDocument,QFont
from PySide6.QtWidgets import QApplication

class SafeDocument(QTextDocument):
    def loadResource(self,typ,url):
        # Never resolve remote or local resources from an imported PDF's HTML.
        return None

def rich_pdf(rect,html):
    if not QApplication.instance():
        raise RuntimeError("リッチテキストの描画にはQtアプリが必要です。")
    data=QByteArray()
    buffer=QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    writer=QPdfWriter(buffer)
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QSizeF(rect.width,rect.height),QPageSize.Unit.Point,
                                  "Box",QPageSize.SizeMatchPolicy.ExactMatch))
    writer.setPageMargins(QMarginsF(0,0,0,0),QPageLayout.Unit.Point)
    doc=SafeDocument()
    doc.documentLayout().setPaintDevice(writer)
    doc.setDocumentMargin(0)
    doc.setHtml(html)
    doc.setTextWidth(rect.width-6)
    if doc.size().height()>rect.height-6+.5:
        raise ValueError("文章が枠に収まりません。枠の高さ・幅を広げてください。")
    painter=QPainter(writer)
    try:
        painter.translate(3,3)
        doc.drawContents(painter)
    finally:
        painter.end()
        buffer.close()
    return bytes(data)

def math_source(source):
    """Accept LaTeX and common Word-style linear shorthand."""
    s=source.strip().strip("$")
    if not s:
        raise ValueError("数式を入力してください。")
    # Convert Word-style parenthesized superscripts and subscripts.
    s=re.sub(r"([_^])\(([^()]*)\)",r"\1{\2}",s)
    s=re.sub(r"(?<![\\\w])sqrt\(([^()]*)\)",r"\\sqrt{\1}",s)
    # Simple parenthesized fractions, without changing LaTeX commands.
    s=re.sub(r"\(([^()]+)\)/\(([^()]+)\)",r"\\frac{\1}{\2}",s)
    for a,b in {"α":r"\alpha ","β":r"\beta ","γ":r"\gamma ","θ":r"\theta ","ω":r"\omega ","π":r"\pi ","μ":r"\mu ","λ":r"\lambda ","Σ":r"\sum ","∑":r"\sum ","∫":r"\int ","∞":r"\infty ","×":r"\times ","÷":r"\div ","≤":r"\leq ","≥":r"\geq ","≠":r"\neq "}.items():
        s=s.replace(a,b)
    return "$"+s+"$"

def equation_pdf(source,size=18,color=(0,0,0)):
    from matplotlib.mathtext import math_to_image
    from matplotlib.font_manager import FontProperties
    from matplotlib import rc_context
    stream=io.BytesIO()
    # Type 42 font output preserves vector text rather than raster images.
    with rc_context({"pdf.fonttype":42,"mathtext.fontset":"stix"}):
        math_to_image(math_source(source),stream,prop=FontProperties(size=size),
                      format="pdf",color=tuple(color))
    return stream.getvalue()

def paint_special(page,rect,text,style):
    """Return True if a special text representation was drawn."""
    if style.get("equation"):
        native=style.get("native_math")
        if native:
            data=base64.b64decode(native["pdf"],validate=True)
        else:
            data=equation_pdf(text,style["size"],style["color"])
        with pdf.open(stream=data,filetype="pdf") as src:
            target=pdf.Rect(rect)+(3,3,-3,-3)
            if target.is_empty:
                raise ValueError("数式の枠が小さすぎます。")
            # Keep the natural type size when possible; shrink only to fit.
            w,h=src[0].rect.width,src[0].rect.height
            factor=min(1,target.width/w,target.height/h)
            w,h=w*factor,h*factor
            x=target.x0 if style.get("align")==0 else target.x1-w if style.get("align")==2 else target.x0+(target.width-w)/2
            y=target.y0+(target.height-h)/2
            page.show_pdf_page(pdf.Rect(x,y,x+w,y+h),src,0)
        return True
    if style.get("rich_html"):
        data=rich_pdf(rect,style["rich_html"])
        with pdf.open(stream=data,filetype="pdf") as src:
            page.show_pdf_page(rect,src,0,keep_proportion=False)
        return True
    return False
