"""Optional native Microsoft Word equation editor, using a private temp document.

No Office installation is required for the independent equation editor.
Only OMML equation elements are retained, not an executable Office document.
"""
import base64
import os
import tempfile
from pathlib import Path
from zipfile import ZipFile
import pymupdf as pdf
from lxml import etree

M="http://schemas.openxmlformats.org/officeDocument/2006/math"
W="http://schemas.openxmlformats.org/wordprocessingml/2006/main"

def safe_omml(xml):
    if len(xml)>500_000:
        raise ValueError("数式データが大きすぎます。")
    parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False)
    root=etree.fromstring(xml.encode("utf-8"),parser)
    if root.tag!="{"+M+"}oMath":
        raise ValueError("数式データの形式が不正です。")
    # Keep math structure and formatting only; no links, fields or objects.
    allowed_word={"rPr","rFonts","b","bCs","i","iCs","sz","szCs","color","lang",
                  "u","vertAlign","rtl","noProof","strike","dstrike","spacing","position",
                  "vanish","highlight","shd","kern"}
    for node in root.iter():
        if not isinstance(node.tag,str):
            raise ValueError("数式データに未対応の要素があります。")
        q=etree.QName(node)
        if q.namespace!=M and not(q.namespace==W and q.localname in allowed_word):
            raise ValueError("数式データに未対応の要素があります。")
        for key in node.attrib:
            ns=etree.QName(key).namespace
            if ns not in (None,M,W):
                raise ValueError("数式データに未対応の属性があります。")
    return root

def crop_equation(path):
    with pdf.open(path) as d:
        if d.page_count!=1:
            raise ValueError("1ページ以内の数式にしてください。")
        p=d[0]
        union=pdf.Rect()
        for kind,bbox in p.get_bboxlog():
            r=pdf.Rect(bbox)&p.rect
            if kind not in ("fill-text","stroke-text","fill-path","stroke-path") or r.is_empty:
                continue
            if r.get_area()>p.rect.get_area()*.9:
                continue
            union|=r
        if union.is_empty:
            raise ValueError("数式を描画できませんでした。")
        clip=(union+(-2,-2,2,2))&p.rect
        with pdf.open() as out:
            page=out.new_page(width=clip.width,height=clip.height)
            page.show_pdf_page(page.rect,d,0,clip=clip)
            return base64.b64encode(out.tobytes(garbage=4,deflate=True)).decode("ascii")

def native_edit(parent,previous=None):
    if os.name!="nt":
        raise RuntimeError("純正Word編集にはWindows版Microsoft Wordが必要です。")
    import win32com.client
    from docx import Document
    from docx.shared import Pt
    from PySide6.QtWidgets import QMessageBox
    with tempfile.TemporaryDirectory(prefix="PDFediting-equation-") as td:
        source=Path(td)/"equation.docx"
        dest=Path(td)/"equation.pdf"
        d=Document()
        p=d.paragraphs[0] if d.paragraphs else d.add_paragraph()
        p.paragraph_format.space_after=Pt(0)
        if previous:
            p._p.append(safe_omml(previous["omml"]))
        else:
            from docx.oxml import parse_xml
            p._p.append(parse_xml('<m:oMath xmlns:m="'+M+'"><m:r><m:t>x</m:t></m:r></m:oMath>'))
        d.save(source)
        app=doc=None
        try:
            app=win32com.client.DispatchEx("Word.Application")
            app.AutomationSecurity=3
            app.Visible=True
            doc=app.Documents.Open(str(source),ReadOnly=False,AddToRecentFiles=False)
            doc.Activate()
            if doc.OMaths.Count:
                doc.OMaths(1).Range.Select()
            msg=QMessageBox(parent)
            msg.setWindowTitle("Wordの純正数式エディター")
            msg.setText("Wordのウィンドウで数式を編集してください。Wordの数式リボン・行列・分数・根号などをそのまま使用できます。")
            msg.setInformativeText("数式を1つだけ残し、Wordは閉じずに、このウィンドウの「PDFへ反映」を押してください。")
            done=msg.addButton("PDFへ反映",QMessageBox.ButtonRole.AcceptRole)
            msg.addButton("キャンセル",QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            if msg.clickedButton()!=done:
                return None
            if doc.OMaths.Count!=1:
                raise ValueError("Word文書には数式を1つだけ配置してください。")
            equation=doc.OMaths(1)
            # Rebuild only the equation in a clean document; do not export
            # anything else the user may have entered in the temporary file.
            doc.Save()
            with ZipFile(source) as z:
                xml=z.read("word/document.xml")
            root=etree.fromstring(xml,etree.XMLParser(resolve_entities=False,no_network=True))
            nodes=root.xpath("//m:oMath",namespaces={"m":M})
            if len(nodes)!=1:
                raise ValueError("数式を1つだけ配置してください。")
            omml=etree.tostring(nodes[0],encoding="unicode")
            clean=Document()
            pp=clean.add_paragraph()
            pp._p.append(safe_omml(omml))
            cleaned=Path(td)/"clean.docx"
            clean.save(cleaned)
            doc.Close(False)
            doc=app.Documents.Open(str(cleaned),ReadOnly=True,AddToRecentFiles=False)
            doc.ExportAsFixedFormat(str(dest),17)
            data=crop_equation(dest)
            return {"omml":omml,"pdf":data}
        finally:
            if doc is not None:
                try:doc.Close(False)
                except Exception:pass
            if app is not None:
                try:
                    if app.Documents.Count==0:app.Quit()
                except Exception:pass
