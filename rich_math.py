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
    """Draw selectable text with built-in PDF fonts, avoiding native HTML shaping."""
    from PySide6.QtGui import QTextCharFormat
    limit=rect.width-6
    if limit<=0 or rect.height<=6:
        raise ValueError("文章の枠が小さすぎます。")
    fonts={}
    def font(name):
        if name not in fonts:
            fonts[name]=pdf.Font(name)
        return fonts[name]
    lines=[]
    block=doc.begin()
    while block.isValid():
        align=block.blockFormat().alignment()
        chars=[]
        it=block.begin()
        while not it.atEnd():
            fragment=it.fragment()
            if fragment.isValid():
                f=fragment.charFormat()
                size=f.fontPointSize() or doc.defaultFont().pointSizeF()
                size=max(4,min(144,size if size>0 else 12))
                families=f.fontFamilies() or [doc.defaultFont().family()]
                family=str(families[0]).lower()
                names=("cour","cobo","coit","cobi") if any(x in family for x in ("courier","consolas","mono")) else ("tiro","tibo","tiit","tibi") if "times" in family or "明朝" in family or ("serif" in family and "sans" not in family) else ("helv","hebo","heit","hebi")
                bold=f.fontWeight()>=600
                name=names[int(bold)+2*int(f.fontItalic())]
                color=f.foreground().color().getRgbF()[:3] if f.foreground().style()!=Qt.BrushStyle.NoBrush else (0,0,0)
                v=f.verticalAlignment()
                dy=0
                actual_size=size
                if v==QTextCharFormat.VerticalAlignment.AlignSubScript:
                    actual_size=size*.7
                    dy=size*.22
                elif v==QTextCharFormat.VerticalAlignment.AlignSuperScript:
                    actual_size=size*.7
                    dy=-size*.35
                for ch in fragment.text():
                    n=name if ord(ch)<256 and font(name).has_glyph(ord(ch)) else "japan"
                    style=(n,actual_size,color,dy,bool(f.fontUnderline()),bool(f.fontStrikeOut()),bool(bold and n=="japan"))
                    if ch in ("\u2028","\n"):
                        chars.append((None,None,0,size))
                    else:
                        if ch=="\t":
                            ch="    "
                        chars.append((ch,style,font(n).text_length(ch,fontsize=actual_size),size))
            it+=1
        line=[]
        width=0
        def push():
            lines.append((line[:],align))
        for item in chars:
            ch,style,w,size=item
            if ch is None:
                push()
                line=[]
                width=0
                continue
            if w>limit:
                raise ValueError("文字が枠に収まりません。")
            if line and width+w>limit+.01:
                # Break at a preceding space when available; CJK may wrap by glyph.
                spaces=[i for i,t in enumerate(line) if t[0].isspace()]
                if spaces and spaces[-1]>0:
                    k=spaces[-1]
                    tail=line[k+1:]
                    line=line[:k]
                    push()
                    line=tail
                    width=sum(t[2] for t in line)
                else:
                    push()
                    line=[]
                    width=0
                if line and width+w>limit+.01:
                    push()
                    line=[]
                    width=0
            if line or not ch.isspace():
                line.append(item)
                width+=w
        push()
        block=block.next()
    with pdf.open() as result:
        page=result.new_page(width=rect.width,height=rect.height)
        y=3.
        for line,align in lines:
            base=max((item[3] for item in line),default=max(4,doc.defaultFont().pointSizeF()))
            asc=max((font(s[0]).ascender*s[1]-s[3] for _,s,_,_ in line),default=base)
            desc=max((-font(s[0]).descender*s[1]+s[3] for _,s,_,_ in line),default=base*.25)
            height=max(base*1.2,asc+desc)
            if y+height>rect.height-3+.1:
                raise ValueError("文章が枠に収まりません。枠を広げてください。")
            width=sum(t[2] for t in line)
            x=3.
            if align & Qt.AlignmentFlag.AlignHCenter:
                x+=(limit-width)/2
            elif align & Qt.AlignmentFlag.AlignRight:
                x+=limit-width
            baseline=y+asc
            runs=[]
            for ch,s,w,_ in line:
                if runs and runs[-1][1]==s:
                    runs[-1][0]+=ch
                    runs[-1][2]+=w
                else:
                    runs.append([ch,s,w])
            for text,s,w in runs:
                name,size,color,dy,underline,strike,bold=s
                opts={"render_mode":2,"border_width":.25} if bold else {}
                page.insert_text((x,baseline+dy),text,fontname=name,fontsize=size,color=color,**opts)
                if underline or strike:
                    for off in ([size*.12] if underline else [])+([-size*.3] if strike else []):
                        page.draw_line((x,baseline+dy+off),(x+w,baseline+dy+off),color=color,width=max(.4,size*.05))
                x+=w
            y+=height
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
