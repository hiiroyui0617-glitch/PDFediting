"""Local conversion and scan processing. No network requests."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
import pymupdf as pdf
from pdf_engine import save_atomic

def scan_image(pix, mode="白黒", deskew=True, max_angle=12):
    import cv2
    import numpy as np
    arr=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,pix.n)
    rgb=arr[:,:,:3].copy()
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    if deskew:
        edges=cv2.Canny(gray,50,150)
        lines=cv2.HoughLinesP(edges,1,np.pi/1800,threshold=80,
                             minLineLength=max(50,pix.width//7),maxLineGap=20)
        angles=[]
        if lines is not None:
            for x1,y1,x2,y2 in lines[:,0]:
                a=np.degrees(np.arctan2(y2-y1,x2-x1))
                a=(a+90)%180-90
                if abs(a)<=max_angle:
                    angles.append(a)
        if len(angles)>=3:
            angle=float(np.median(angles))
            if abs(angle)>.15:
                h,w=gray.shape
                matrix=cv2.getRotationMatrix2D((w/2,h/2),angle,1)
                rgb=cv2.warpAffine(rgb,matrix,(w,h),flags=cv2.INTER_CUBIC,
                                   borderMode=cv2.BORDER_CONSTANT,borderValue=(255,255,255))
                gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    if mode=="白黒":
        denoise=cv2.medianBlur(gray,3)
        output=cv2.adaptiveThreshold(denoise,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                     cv2.THRESH_BINARY,35,15)
    elif mode=="グレースケール":
        output=cv2.createCLAHE(clipLimit=2,tileGridSize=(8,8)).apply(gray)
    elif mode=="カラー補正":
        lab=cv2.cvtColor(rgb,cv2.COLOR_RGB2LAB)
        lab[:,:,0]=cv2.createCLAHE(clipLimit=1.8,tileGridSize=(8,8)).apply(lab[:,:,0])
        output=cv2.cvtColor(lab,cv2.COLOR_LAB2BGR)
    else:
        output=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
    ok,encoded=cv2.imencode(".png",output)
    if not ok:
        raise RuntimeError("画像変換に失敗しました。")
    return encoded.tobytes()

def make_scan(doc, indices, dest, mode, dpi=300, deskew=True, language=None,
              tessdata=None, keep_text=False, password=None, progress=None):
    with pdf.open() as out:
        for k,i in enumerate(indices):
            if progress:
                progress(k,len(indices))
            p=doc[i]
            if keep_text and len(p.get_text().strip())>=30:
                out.insert_pdf(doc,from_page=i,to_page=i)
                continue
            # Limit unusually huge scans to avoid exhausting memory.
            actual=max(36,min(dpi,int(72*4800/max(p.rect.width,p.rect.height))))
            pix=p.get_pixmap(dpi=actual,colorspace=pdf.csRGB,alpha=False)
            png=scan_image(pix,mode,deskew)
            if language:
                img=pdf.Pixmap(png)
                img.set_dpi(actual,actual)
                if img.colorspace.n!=3:
                    img=pdf.Pixmap(pdf.csRGB,img)
                kwargs={"language":language}
                if tessdata:
                    kwargs["tessdata"]=tessdata
                with pdf.open(stream=img.pdfocr_tobytes(**kwargs),filetype="pdf") as src:
                    # Preserve original physical page dimensions despite pixel rounding.
                    page=out.new_page(width=p.rect.width,height=p.rect.height)
                    page.show_pdf_page(page.rect,src,0,keep_proportion=False)
            else:
                page=out.new_page(width=p.rect.width,height=p.rect.height)
                page.insert_image(page.rect,stream=png,keep_proportion=False)
        save_atomic(out,dest,password)

def office_to_pdf(source, dest):
    source=Path(source).resolve()
    dest=Path(dest).resolve()
    ext=source.suffix.lower()
    if ext not in (".docx",".doc",".xlsx",".xls",".pptx",".ppt",".odt",".ods",".odp"):
        raise ValueError("対応するOfficeファイルを選択してください。")
    candidates=[shutil.which("soffice"),shutil.which("libreoffice")]
    for key in ("ProgramFiles","ProgramFiles(x86)"):
        if os.environ.get(key):
            candidates.append(str(Path(os.environ[key])/"LibreOffice/program/soffice.exe"))
    exe=next((x for x in candidates if x and Path(x).is_file()),None)
    with tempfile.TemporaryDirectory() as folder:
        folder=Path(folder)
        if exe:
            # Use an isolated profile, rather than the user's running Office session.
            proc=subprocess.run([exe,"-env:UserInstallation="+(folder/"profile").as_uri(),
                 "--headless","--convert-to","pdf","--outdir",str(folder),str(source)],
                 capture_output=True,timeout=180)
            result=folder/(source.stem+".pdf")
            if proc.returncode or not result.is_file():
                raise RuntimeError("LibreOfficeで変換できませんでした。")
        elif os.name=="nt":
            result=folder/"converted.pdf"
            office_com(source,result)
        else:
            raise RuntimeError("LibreOfficeまたはWindows版Microsoft Officeが必要です。")
        with pdf.open(result) as doc:
            save_atomic(doc,dest)

def office_com(source,dest):
    try:
        import win32com.client
    except ImportError as exc:
        raise RuntimeError("LibreOfficeまたはMicrosoft Officeとpywin32が必要です。") from exc
    ext=source.suffix.lower()
    app=obj=None
    try:
        if ext in (".doc",".docx"):
            app=win32com.client.DispatchEx("Word.Application")
            app.AutomationSecurity=3
            app.DisplayAlerts=0
            obj=app.Documents.Open(str(source),ReadOnly=True,AddToRecentFiles=False)
            obj.ExportAsFixedFormat(str(dest),17)
        elif ext in (".xls",".xlsx"):
            app=win32com.client.DispatchEx("Excel.Application")
            app.AutomationSecurity=3
            app.DisplayAlerts=False
            obj=app.Workbooks.Open(str(source),UpdateLinks=0,ReadOnly=True,AddToMru=False)
            obj.ExportAsFixedFormat(0,str(dest))
        elif ext in (".ppt",".pptx"):
            app=win32com.client.DispatchEx("PowerPoint.Application")
            app.AutomationSecurity=3
            obj=app.Presentations.Open(str(source),ReadOnly=True,WithWindow=False)
            obj.SaveAs(str(dest),32)
        else:
            raise ValueError("この形式はLibreOfficeが必要です。")
    finally:
        if obj:
            try:
                if ext in (".doc",".docx",".xls",".xlsx"):
                    obj.Close(False)
                else:
                    obj.Close()
            except Exception:
                pass
        if app:
            try:
                app.Quit()
            except Exception:
                pass

def export_word(doc, path, layout):
    if layout=="レイアウト優先（編集可能・近似）":
        from pdf2docx import Converter
        with tempfile.TemporaryDirectory() as folder:
            src=Path(folder)/"source.pdf"
            doc.save(src,encryption=pdf.PDF_ENCRYPT_NONE)
            conv=Converter(str(src))
            try:
                conv.convert(str(path),start=0,end=None)
            finally:
                conv.close()
    else:
        from docx import Document
        out=Document()
        for i,p in enumerate(doc):
            if i:
                out.add_page_break()
            for line in p.get_text(sort=True).splitlines():
                out.add_paragraph(line)
        out.save(path)

def export_excel(doc,path):
    from openpyxl import Workbook
    book=Workbook()
    summary=book.active
    summary.title="概要"
    summary.append(["ページ","表数"])
    total=0
    for i,p in enumerate(doc):
        found=p.find_tables().tables
        summary.append([i+1,len(found)])
        for j,table in enumerate(found):
            sheet=book.create_sheet(f"P{i+1}_T{j+1}")
            for rn,row in enumerate(table.extract(),1):
                for cn,value in enumerate(row,1):
                    cell=sheet.cell(rn,cn)
                    if value is not None:
                        cell.value=str(value)
                        cell.data_type="s"
            total+=1
    book.save(path)
    return total

def export_powerpoint(doc,path):
    from pptx import Presentation
    from pptx.util import Inches
    import io
    prs=Presentation()
    first=doc[0].rect
    ratio=max(.3,min(3,first.width/first.height))
    prs.slide_height=Inches(7.5)
    prs.slide_width=Inches(7.5*ratio)
    for p in doc:
        slide=prs.slides.add_slide(prs.slide_layouts[6])
        pix=p.get_pixmap(dpi=150,alpha=False)
        factor=min(prs.slide_width/pix.width,prs.slide_height/pix.height)
        w,h=int(pix.width*factor),int(pix.height*factor)
        slide.shapes.add_picture(io.BytesIO(pix.tobytes("png")),
                  (prs.slide_width-w)//2,(prs.slide_height-h)//2,width=w,height=h)
    prs.save(path)
