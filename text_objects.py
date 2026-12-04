"""Editable PDF paragraphs and persistent FreeText boxes (PDFediting 1.0)."""
import json
import uuid
import os
import re
from pathlib import Path
import pymupdf as pdf

KEY="PDFeditingBox"
DEFAULT={"size":12.0,"color":[0,0,0],"family":"自動","bold":False,"italic":False,"align":0}

def style_for(text, style=None):
    s={**DEFAULT,**(style or {})}
    s["size"]=max(4,min(144,float(s["size"])))
    s["color"]=[max(0,min(1,float(x))) for x in s["color"]]
    s["align"]=max(0,min(2,int(s["align"])))
    cjk=any(ord(c)>255 for c in text)
    if cjk:
        name="japan"
    else:
        family=s["family"]
        names={"Times":("tiro","tibo","tiit","tibi"),"Courier":("cour","cobo","coit","cobi")}
        fonts=names.get(family,("helv","hebo","heit","hebi"))
        name=fonts[int(bool(s["bold"]))+2*int(bool(s["italic"]))]
    return s,name,cjk

def draw_text(page,rect,text,style=None,padding=3):
    s,name,cjk=style_for(text,style)
    if s.get("rich_html") or s.get("equation"):
        from rich_math import paint_special
        if paint_special(page,rect,text,s):
            return
    r=pdf.Rect(rect)+(padding,padding,-padding,-padding)
    if r.is_empty:
        raise ValueError("テキストボックスが小さすぎます。")
    if not text.strip():
        return
    opts={}
    # Windows Japanese fonts, when available; otherwise use built-in CJK.
    family=s["family"]
    fonts={"游ゴシック":("YuGothR.ttc","YuGothB.ttc"),
           "メイリオ":("meiryo.ttc","meiryob.ttc"),
           "ＭＳ ゴシック":("msgothic.ttc","msgothic.ttc")}
    if cjk and family in fonts and os.name=="nt":
        file=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/fonts[family][int(bool(s["bold"]))]
        if file.is_file():
            try:
                font=pdf.Font(fontfile=str(file))
                if all(font.has_glyph(ord(ch)) for ch in text if not ch.isspace()):
                    name="UserCJK"+str(abs(hash(str(file))))
                    opts["fontfile"]=str(file)
            except Exception:
                pass
    if cjk and s["bold"] and "fontfile" not in opts:
        opts.update(render_mode=2,border_width=.3)
    if page.insert_textbox(r,text,fontsize=s["size"],fontname=name,
                           color=tuple(s["color"]),align=s["align"],lineheight=1.2,**opts)<0:
        raise ValueError("文章が枠内に収まりません。枠を広げるか文字サイズを小さくしてください。")

def box_list(page):
    result=[]
    for annot in page.annots() or []:
        if annot.type[0]!=pdf.PDF_ANNOT_FREE_TEXT:
            continue
        typ,raw=page.parent.xref_get_key(annot.xref,KEY)
        if typ!="string":
            continue
        try:
            info=json.loads(raw)
            result.append({"id":info["id"],"style":{**DEFAULT,**info["style"]},
                           "text":annot.info.get("content",""),"rect":pdf.Rect(annot.rect),
                           "xref":annot.xref,"kind":"box"})
        except (ValueError,KeyError,TypeError):
            continue
    return result

def box_at(page,point):
    return next((b for b in reversed(box_list(page)) if b["rect"].contains(point)),None)

def put_box(page, rect, text, style=None, box_id=None):
    """A standard printable FreeText annotation with a Unicode font appearance.

    The custom key retains formatting across reopen; the appearance is real PDF
    text (not a screenshot). Existing page content is not rasterized.
    """
    rect=pdf.Rect(rect)
    if rect.is_empty or not (page.rect*page.derotation_matrix).contains(rect):
        raise ValueError("テキストボックスをページ内に配置してください。")
    if not text.strip():
        raise ValueError("文字を入力してください。")
    style,_,_=style_for(text,style)
    box_id=box_id or uuid.uuid4().hex
    doc=page.parent
    # Validate text fit before modifying the working page.
    with pdf.open() as source:
        src=source.new_page(width=rect.width,height=rect.height)
        draw_text(src,src.rect,text,style)
        prior=next((b for b in box_list(page) if b["id"]==box_id),None)
        if prior:
            page.delete_annot(page.load_annot(prior["xref"]))
        annot=page.add_freetext_annot(rect," ",fontsize=style["size"],
                                     fontname="helv",border_width=0,fill_color=None)
        xref=annot.xref
        # Import the appearance as an independent Form XObject, then remove
        # the temporary page painting command (only the annotation displays it).
        page.wrap_contents()
        old=page.get_contents()
        before_names={name for _,name,invoker,_ in page.get_xobjects() if invoker==0}
        appearance=page.show_pdf_page(rect,source,0,keep_proportion=False)
        added=[name for _,name,invoker,_ in page.get_xobjects() if invoker==0 and name not in before_names]
        doc.xref_set_key(page.xref,"Contents","["+" ".join(f"{x} 0 R" for x in old)+"]")
        doc.xref_set_key(xref,"AP/N",f"{appearance} 0 R")
        # Remove the unused painting resource so previous edits are not retained.
        rt,rr=doc.xref_get_key(page.xref,"Resources")
        if rt=="xref":
            resource_xref=int(rr.split()[0])
            typ,resources=doc.xref_get_key(resource_xref,"XObject")
            if typ=="dict":
                for name in added:
                    resources=re.sub(r"/"+re.escape(name)+r"\s+\d+\s+\d+\s+R","",resources)
                doc.xref_set_key(resource_xref,"XObject",resources)
        doc.xref_set_key(xref,"Contents",pdf.get_pdf_str(text))
        doc.xref_set_key(xref,"Subj",pdf.get_pdf_str("PDFediting Text Box"))
        doc.xref_set_key(xref,KEY,pdf.get_pdf_str(json.dumps({"id":box_id,"style":style},ensure_ascii=False)))
        doc.xref_set_key(xref,"F","4")
    return box_id

def delete_box(page,box_id):
    item=next((b for b in box_list(page) if b["id"]==box_id),None)
    if item:
        page.delete_annot(page.load_annot(item["xref"]))

def paragraph_at(page,point):
    # Annotation text is filtered out from extraction by using a temporary
    # annotation-free copy if managed boxes exist.
    source=page
    tmp=None
    if any(True for _ in page.annots() or []):
        tmp=pdf.open()
        tmp.insert_pdf(page.parent,from_page=page.number,to_page=page.number,annots=False,widgets=False)
        source=tmp[0]
    try:
        blocks=source.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"]
        for block in blocks:
            if block.get("type")!=0 or not pdf.Rect(block["bbox"]).contains(point):
                continue
            lines=block.get("lines",[])
            if not lines or any(tuple(line["dir"])!=(1.0,0.0) for line in lines):
                continue
            spans=[s for l in lines for s in l["spans"] if s["text"].strip()]
            if not spans:
                continue
            text="\n".join("".join(s["text"] for s in l["spans"]) for l in lines)
            first=spans[0]
            rect=pdf.Rect(block["bbox"])
            bounds=page.rect*page.derotation_matrix
            # Give single lines and short paragraphs enough vertical room for
            # font metrics and a small edit; never cover the next text block.
            limit=bounds.y1
            right=bounds.x1
            for other in blocks:
                if other is block or other.get("type")!=0:continue
                o=pdf.Rect(other["bbox"])
                if o.y0>=rect.y1-.1 and o.x0<rect.x1 and o.x1>rect.x0:
                    limit=min(limit,o.y0)
                if o.x0>=rect.x1-.1 and o.y0<rect.y1 and o.y1>rect.y0:
                    right=min(right,o.x0)
            size=first["size"]
            editrect=pdf.Rect(max(bounds.x0,rect.x0-3),max(bounds.y0,rect.y0-3),
                min(right,max(rect.x1+3,rect.x0+min(200,bounds.width*.5))),
                min(limit,max(rect.y1+8,rect.y0+size*1.8+6)))
            font=first.get("font","").lower()
            color=[((first["color"]>>shift)&255)/255 for shift in (16,8,0)]
            return {"kind":"paragraph","rect":editrect,"original_rect":rect,
                    "text":text,"style":{**DEFAULT,"size":size,"color":color,
                    "bold":bool(first.get("flags",0)&16),"italic":bool(first.get("flags",0)&2),
                    "family":"Times" if "times" in font else "Courier" if "courier" in font else "自動"},
                    "spans":[pdf.Rect(s["bbox"]) for s in spans]}
        return None
    finally:
        if tmp:tmp.close()

def replace_paragraph(page,item,rect,text,style):
    """Remove only original text; preserve unrelated vectors/images."""
    rect=pdf.Rect(rect)
    if rect.is_empty or not (page.rect*page.derotation_matrix).contains(rect):
        raise ValueError("編集範囲がページ外です。")
    # Validate fit before removing original text.
    if text.strip():
        with pdf.open() as trial:
            p=trial.new_page(width=rect.width,height=rect.height)
            draw_text(p,p.rect,text,style)
    if any(a.type[0]==pdf.PDF_ANNOT_REDACT for a in page.annots() or []):
        raise ValueError("未適用の墨消し注釈があります。先に処理してください。")
    for r in item["spans"]:
        # Slightly shrink vertically to avoid touching adjacent line glyphs.
        r=pdf.Rect(r)
        inset=r.height*.18
        page.add_redact_annot(pdf.Rect(r.x0,r.y0+inset,r.x1,r.y1-inset),fill=False,cross_out=False)
    page.apply_redactions(images=0,graphics=0,text=0)
    # Page content, rather than an annotation: selectable standard PDF text.
    draw_text(page,rect,text,style)
