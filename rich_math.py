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

def _portable_rich_pdf(rect, doc):
    """Render Qt text fragments without loading HTML resources or OS fonts."""
    from html import escape
    from PySide6.QtGui import QTextCharFormat
    body=[]
    block=doc.begin()
    while block.isValid():
        align=block.blockFormat().alignment()
        alignment=("center" if align & Qt.AlignmentFlag.AlignHCenter else
                   "right" if align & Qt.AlignmentFlag.AlignRight else
                   "justify" if align & Qt.AlignmentFlag.AlignJustify else "left")
        spans=[]
        it=block.begin()
        while not it.atEnd():
            fragment=it.fragment()
            if fragment.isValid():
                f=fragment.charFormat()
                text=escape(fragment.text()).replace("\u2028","<br/>").replace("\n","<br/>")
                size=f.fontPointSize()
                if size<=0:
                    size=doc.defaultFont().pointSizeF()
                size=size if size>0 else 12
                family=f.fontFamily() or doc.defaultFont().family()
                low=family.lower()
                face="monospace" if any(x in low for x in ("courier","consolas","mono")) else "serif" if any(x in low for x in ("times","serif","明朝")) and "sans" not in low else "sans-serif"
                css=[f"font-size:{max(4,min(144,size))}pt",f"font-family:{face}"]
                if f.fontWeight()>=600: css.append("font-weight:bold")
                if f.fontItalic(): css.append("font-style:italic")
                if f.fontUnderline(): css.append("text-decoration:underline")
                elif f.fontStrikeOut(): css.append("text-decoration:line-through")
                if f.foreground().style()!=Qt.BrushStyle.NoBrush:
                    css.append("color:"+f.foreground().color().name())
                v=f.verticalAlignment()
                if v==QTextCharFormat.VerticalAlignment.AlignSubScript:
                    text="<sub>"+text+"</sub>"
                elif v==QTextCharFormat.VerticalAlignment.AlignSuperScript:
                    text="<sup>"+text+"</sup>"
                spans.append('<span style="'+";".join(css)+'">'+text+"</span>")
            it+=1
        body.append('<p style="margin:0; padding:0; text-align:'+alignment+';">'+("".join(spans) or "<br/>")+"</p>")
        block=block.next()
    with pdf.open() as result:
        page=result.new_page(width=rect.width,height=rect.height)
        target=pdf.Rect(3,3,rect.width-3,rect.height-3)
        if target.is_empty:
            raise ValueError("文章の枠が小さすぎます。")
        spare,_=page.insert_htmlbox(target,"".join(body),
            css="body { margin:0; padding:0; } p { white-space:pre-wrap; }",
            scale_low=1)
        if spare<0:
            raise ValueError("文章が枠に収まりません。枠を広げてください。")
        if doc.toPlainText().strip() and not page.get_text().strip():
            raise ValueError("文字のPDF出力に失敗しました。")
        return result.tobytes(garbage=4,deflate=True)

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
    raw=bytes(data)
    # Qt's PDF backend varies across versions and font drivers. If the
    # result loses text, use a resource-free vector renderer instead.
    expected="".join(doc.toPlainText().split())
    try:
        with pdf.open(stream=raw,filetype="pdf") as check:
            actual="".join(check[0].get_text().split())
        if not expected or (actual and expected==actual):
            return raw
    except Exception:
        pass
    return _portable_rich_pdf(rect,doc)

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
