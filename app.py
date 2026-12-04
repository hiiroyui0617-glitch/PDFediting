import sys
from pathlib import Path
import pymupdf as pdf
from PySide6.QtCore import Qt, QRect, QPoint, Signal
from PySide6.QtGui import QAction, QColor, QImage, QPixmap, QKeySequence
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,
    QGraphicsView,QGraphicsScene,QRubberBand,QListWidget,QListWidgetItem,QSplitter,
    QToolBar,QComboBox,QFileDialog,QInputDialog,QMessageBox,QLabel,QSpinBox,
    QColorDialog,QPushButton)
from pdf_engine import Session, open_pdf, save_atomic, parse_pages, replace_span, font_name

class Canvas(QGraphicsView):
    selected = Signal(object)
    def __init__(self):
        super().__init__()
        self._scene=QGraphicsScene(self)
        self.setScene(self._scene)
        self.setBackgroundBrush(QColor("#4a505b"))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.mode = "閲覧"
        self.start = None
        self.band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
    def set_mode(self, mode):
        self.mode = mode
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag if mode=="閲覧"
                         else QGraphicsView.DragMode.NoDrag)
    def mousePressEvent(self, e):
        if self.mode != "閲覧" and e.button()==Qt.MouseButton.LeftButton:
            self.start=e.position().toPoint()
            self.band.setGeometry(QRect(self.start,self.start))
            self.band.show()
            e.accept()
        else:
            super().mousePressEvent(e)
    def mouseMoveEvent(self,e):
        if self.start is not None:
            self.band.setGeometry(QRect(self.start,e.position().toPoint()).normalized())
            e.accept()
        else:
            super().mouseMoveEvent(e)
    def mouseReleaseEvent(self,e):
        if self.start is not None and e.button()==Qt.MouseButton.LeftButton:
            a=self.mapToScene(self.start)
            b=self.mapToScene(e.position().toPoint())
            self.start=None
            self.band.hide()
            self.selected.emit((a.x(),a.y(),b.x(),b.y()))
            e.accept()
        else:
            super().mouseReleaseEvent(e)

class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.session=None
        self.path=None
        self.password=None
        self.dirty=False
        self.index=0
        self.scale=1.5
        self.color=(0,0,0)
        self.matches=[]
        self.match_index=-1
        self.setWindowTitle("PDFediting")
        self.resize(1400,900)
        self.canvas=Canvas()
        self.canvas.selected.connect(self.selection)
        self.pages=QListWidget()
        self.pages.setMaximumWidth(190)
        self.pages.currentRowChanged.connect(self.goto)
        split=QSplitter()
        split.addWidget(self.pages)
        split.addWidget(self.canvas)
        split.setSizes([170,1100])
        self.setCentralWidget(split)
        self.build_actions()
        self.setAcceptDrops(True)
        self.statusBar().showMessage("PDFを開くか、ウィンドウへドラッグしてください。")
    @property
    def doc(self):
        return self.session.doc
    def action(self, container, label, fn, key=None):
        a=QAction(label,self)
        if key:
            a.setShortcut(QKeySequence(key))
        a.triggered.connect(lambda checked=False: self.guard(fn))
        container.addAction(a)
        return a
    def guard(self,fn):
        try:
            fn()
        except Exception as e:
            QMessageBox.warning(self,"PDFediting",str(e))
    def require(self):
        if not self.session:
            raise ValueError("先にPDFを開いてください。")
    def build_actions(self):
        m=self.menuBar()
        file=m.addMenu("ファイル")
        edit=m.addMenu("編集")
        page=m.addMenu("ページ")
        export=m.addMenu("変換・出力")
        view=m.addMenu("表示")
        bar=QToolBar("基本操作")
        bar.setMovable(False)
        self.addToolBar(bar)
        for label,fn,key in [
            ("開く",self.open_dialog,"Ctrl+O"),("新規PDF",self.new_pdf,"Ctrl+N"),
            ("名前を付けて保存",self.save,"Ctrl+Shift+S"),("保存",self.save,"Ctrl+S"),
            ("パスワード付き保存",lambda:self.save(True),None)]:
            a=self.action(file,label,fn,key)
            if label in ("開く","保存"):
                bar.addAction(a)
        for label,fn,key in [("元に戻す",self.undo,"Ctrl+Z"),("やり直す",self.redo,"Ctrl+Y"),
                              ("文字検索",self.search,"Ctrl+F"),("次の検索結果",self.next_match,"F3"),
                              ("文書情報",self.metadata,None)]:
            a=self.action(edit,label,fn,key)
            if label in ("元に戻す","やり直す","文字検索"):
                bar.addAction(a)
        bar.addSeparator()
        self.mode=QComboBox()
        self.mode.addItems(["閲覧","文字をコピー","文字を追加","既存文字を置換","画像を追加",
                            "ハイライト","下線","取り消し線","コメント","四角形","線",
                            "白塗り（重ね描き）","墨消し（内容削除）","トリミング"])
        self.mode.currentTextChanged.connect(self.canvas.set_mode)
        bar.addWidget(self.mode)
        self.size=QSpinBox()
        self.size.setRange(6,120)
        self.size.setValue(12)
        self.size.setSuffix(" pt")
        bar.addWidget(self.size)
        self.action(bar,"色",self.choose_color)
        bar.addSeparator()
        self.action(bar,"前へ",lambda:self.goto(self.index-1),"PageUp")
        self.action(bar,"次へ",lambda:self.goto(self.index+1),"PageDown")
        self.action(bar,"−",lambda:self.zoom(1/1.2))
        self.action(bar,"＋",lambda:self.zoom(1.2))
        self.action(bar,"幅に合わせる",self.fit_width)
        for label,fn in [
            ("右90°回転",lambda:self.rotate(90)),("左90°回転",lambda:self.rotate(-90)),
            ("上へ移動",lambda:self.move(-1)),("下へ移動",lambda:self.move(1)),
            ("複製",self.duplicate),("削除",self.delete),("空白ページ追加",self.blank),
            ("PDFを挿入・結合",self.merge),("画像をページとして追加",self.image_page),
            ("ページ抽出",self.extract),("ページごとに分割",self.split_pages),
            ("注釈を削除（現在のページ）",self.remove_annotations)]:
            self.action(page,label,fn)
        self.action(view,"拡大",lambda:self.zoom(1.2),"Ctrl++")
        self.action(view,"縮小",lambda:self.zoom(1/1.2),"Ctrl+-")
        self.action(view,"幅に合わせる",self.fit_width)
        self.action(export,"PNG画像として出力",self.export_png)
        self.action(export,"テキストとして出力",self.export_text)
        self.action(export,"検索可能PDF（OCR・別ファイル）",self.ocr)
    def choose_color(self):
        c=QColorDialog.getColor(QColor.fromRgbF(*self.color),self)
        if c.isValid():
            self.color=(c.redF(),c.greenF(),c.blueF())
    def discard_ok(self):
        return not self.dirty or QMessageBox.question(self,"未保存","未保存の変更を破棄しますか？")==QMessageBox.StandardButton.Yes
    def load_session(self,doc,path=None,password=None):
        if self.session:
            self.doc.close()
        self.session=Session(doc)
        self.path=path
        self.password=password
        self.index=0
        self.dirty=False
        self.matches=[]
        self.match_index=-1
        self.refresh()
    def read_doc(self,path):
        password=None
        try:
            d=open_pdf(path)
        except PermissionError:
            password,ok=QInputDialog.getText(self,"暗号化PDF","パスワード：",__import__("PySide6.QtWidgets",fromlist=["QLineEdit"]).QLineEdit.EchoMode.Password)
            if not ok:
                return None,None
            d=open_pdf(path,password)
        # Keep the working PDF in memory so the source file is never locked.
        try:
            data=d.tobytes(encryption=pdf.PDF_ENCRYPT_NONE)
        finally:
            d.close()
        return pdf.open(stream=data,filetype="pdf"),password
    def open_dialog(self):
        path,_=QFileDialog.getOpenFileName(self,"PDFを開く","","PDF (*.pdf)")
        if path:
            self.open_path(path)
    def open_path(self,path):
        if not self.discard_ok():
            return
        d,pw=self.read_doc(path)
        if d:
            self.load_session(d,path,pw)
    def new_pdf(self):
        if self.discard_ok():
            d=pdf.open()
            d.new_page(width=595.28,height=841.89)
            self.load_session(d)
            self.dirty=True
            self.title()
    def title(self):
        name=Path(self.path).name if self.path else "新規PDF"
        self.setWindowTitle(("＊" if self.dirty else "")+name+" — PDFediting")
    def refresh(self):
        self.index=max(0,min(self.index,self.doc.page_count-1))
        self.pages.blockSignals(True)
        self.pages.clear()
        for i,p in enumerate(self.doc):
            item=QListWidgetItem(f"{i+1:03d}  |  {p.rotation}°")
            self.pages.addItem(item)
        self.pages.setCurrentRow(self.index)
        self.pages.blockSignals(False)
        self.render()
        self.title()
    def goto(self,i):
        if not self.session or not 0<=i<self.doc.page_count:
            return
        self.index=i
        self.pages.blockSignals(True)
        self.pages.setCurrentRow(i)
        self.pages.blockSignals(False)
        self.render()
        self.canvas.verticalScrollBar().setValue(0)
    def render(self,marks=None):
        p=self.doc[self.index]
        self.scale=min(self.scale, 6000/max(p.rect.width,p.rect.height,1))
        pix=p.get_pixmap(matrix=pdf.Matrix(self.scale,self.scale),alpha=False)
        img=QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888).copy()
        s=self.canvas.scene()
        s.clear()
        s.addPixmap(QPixmap.fromImage(img))
        s.setSceneRect(0,0,pix.width,pix.height)
        self.render_size=(pix.width,pix.height)
        if marks:
            from PySide6.QtGui import QPen,QBrush
            for r in marks:
                r=pdf.Rect(r)*p.rotation_matrix
                sx=pix.width/p.rect.width
                sy=pix.height/p.rect.height
                s.addRect(r.x0*sx,r.y0*sy,r.width*sx,r.height*sy,QPen(QColor("#ef8b00")),QBrush(QColor(255,180,0,80)))
        self.statusBar().showMessage(f"{self.index+1} / {self.doc.page_count} ページ   |   {self.scale*100:.0f}%   |   {p.rect.width:.0f} × {p.rect.height:.0f} pt")
    def zoom(self,f):
        self.require()
        self.scale=max(.25,min(5,self.scale*f))
        self.render()
    def fit_width(self):
        self.require()
        self.scale=max(.05,min(5,(self.canvas.viewport().width()-25)/self.doc[self.index].rect.width))
        self.render()
    def mutate(self,fn,new_index=None):
        self.require()
        self.session.edit(self.index,fn)
        if new_index is not None:
            self.index=new_index
        self.dirty=True
        self.matches=[]
        self.refresh()
    def undo(self):
        self.require()
        if self.session.undo_stack:
            self.index=self.session.undo(self.index)
            self.dirty=True
            self.matches=[]
            self.refresh()
    def redo(self):
        self.require()
        if self.session.redo_stack:
            self.index=self.session.redo(self.index)
            self.dirty=True
            self.matches=[]
            self.refresh()
    def save(self,protect=False):
        self.require()
        password=self.password
        if protect:
            from PySide6.QtWidgets import QLineEdit
            password,ok=QInputDialog.getText(self,"暗号化","新しいパスワード（空欄不可）：",QLineEdit.EchoMode.Password)
            if not ok:
                return
            if not password:
                raise ValueError("空のパスワードは使用できません。")
            again,ok=QInputDialog.getText(self,"確認","もう一度入力：",QLineEdit.EchoMode.Password)
            if not ok or again!=password:
                raise ValueError("パスワードが一致しません。")
        default=str(Path(self.path).with_stem(Path(self.path).stem+"_edited")) if self.path else "edited.pdf"
        dest,_=QFileDialog.getSaveFileName(self,"PDFを保存",default,"PDF (*.pdf)")
        if not dest:
            return
        if not dest.lower().endswith(".pdf"):
            dest+=".pdf"
        save_atomic(self.doc,dest,password)
        self.path=dest
        self.password=password
        self.dirty=False
        self.title()
        self.statusBar().showMessage("保存しました："+dest,5000)
    def selection(self,coords):
        self.guard(lambda:self.apply_selection(coords))
    def apply_selection(self,coords):
        self.require()
        p=self.doc[self.index]
        x1,y1,x2,y2=coords
        w,h=self.render_size
        a=pdf.Point(x1*p.rect.width/w,y1*p.rect.height/h)*p.derotation_matrix
        b=pdf.Point(x2*p.rect.width/w,y2*p.rect.height/h)*p.derotation_matrix
        bounds=p.rect*p.derotation_matrix
        r=pdf.Rect(a,b).normalize() & bounds
        mode=self.mode.currentText()
        if not bounds.contains(a):
            return
        if mode=="既存文字を置換":
            candidates=[]
            for block in p.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"]:
                for line in block.get("lines",[]):
                    if tuple(line.get("dir",()))!=(1.0,0.0):
                        continue
                    for span in line["spans"]:
                        if pdf.Rect(span["bbox"]).contains(a):
                            candidates.append(span)
            if not candidates:
                raise ValueError("横書きの既存文字をクリックしてください。スキャン画像には使用できません。")
            span=min(candidates,key=lambda x:pdf.Rect(x["bbox"]).get_area())
            t,ok=QInputDialog.getText(self,"既存文字を置換","同じ文字ブロックを置換：",text=span["text"])
            if ok and t!=span["text"]:
                self.mutate(lambda d:replace_span(d[self.index],span,t))
            return
        if mode=="コメント":
            t,ok=QInputDialog.getMultiLineText(self,"コメント","コメント内容：")
            if ok and t:
                self.mutate(lambda d:d[self.index].add_text_annot(a,t))
            return
        if mode=="線":
            if a!=b:
                self.mutate(lambda d:d[self.index].draw_line(a,b,color=self.color,width=1.5))
            return
        if r.is_empty or r.width<2 or r.height<2:
            raise ValueError("マウスで範囲をドラッグしてください。")
        if mode=="文字をコピー":
            QApplication.clipboard().setText(p.get_textbox(r))
            self.statusBar().showMessage("選択範囲の文字をコピーしました。",3000)
        elif mode=="文字を追加":
            t,ok=QInputDialog.getMultiLineText(self,"文字の追加","入力する文字：")
            if ok and t:
                def add(d):
                    pg=d[self.index]
                    remaining=pg.insert_textbox(r,t,fontsize=self.size.value(),
                       fontname=font_name(t),color=self.color,rotate=pg.rotation)
                    if remaining<0:
                        raise ValueError("文字が入りません。範囲を広げるか文字サイズを小さくしてください。")
                self.mutate(add)
        elif mode=="画像を追加":
            f,_=QFileDialog.getOpenFileName(self,"画像","","画像 (*.png *.jpg *.jpeg *.bmp *.tif *.webp)")
            if f:
                self.mutate(lambda d:d[self.index].insert_image(r,filename=f,keep_proportion=True))
        elif mode in ("ハイライト","下線","取り消し線"):
            def mark(d):
                pg=d[self.index]
                boxes=[]
                for word in pg.get_text("words"):
                    wr=pdf.Rect(word[:4])
                    if (wr&r).get_area()>=wr.get_area()*.3:
                        boxes.append(wr)
                if not boxes:
                    boxes=[r]
                method={"ハイライト":pg.add_highlight_annot,"下線":pg.add_underline_annot,
                        "取り消し線":pg.add_strikeout_annot}[mode]
                method(boxes)
            self.mutate(mark)
        elif mode=="四角形":
            self.mutate(lambda d:d[self.index].draw_rect(r,color=self.color,width=1.5))
        elif mode=="白塗り（重ね描き）":
            self.mutate(lambda d:d[self.index].draw_rect(r,color=None,fill=(1,1,1)))
        elif mode=="墨消し（内容削除）":
            if QMessageBox.question(self,"内容削除","範囲内の文字・画像・交差する線画を削除します。必要な内容が消えないか保存前に確認してください。")==QMessageBox.StandardButton.Yes:
                def redact(d):
                    pg=d[self.index]
                    pg.add_redact_annot(r,fill=(0,0,0))
                    pg.apply_redactions(images=2,graphics=2,text=0)
                self.mutate(redact)
        elif mode=="トリミング":
            def crop(d):
                pg=d[self.index]
                offset=pg.cropbox_position
                pg.set_cropbox(pdf.Rect(r.x0+offset.x,r.y0+offset.y,r.x1+offset.x,r.y1+offset.y))
            self.mutate(crop)
    def rotate(self,n):
        self.mutate(lambda d:d[self.index].set_rotation((d[self.index].rotation+n)%360))
    def move(self,delta):
        self.require()
        j=self.index+delta
        if 0<=j<self.doc.page_count:
            # move_page inserts before the target in the original order.
            order=list(range(self.doc.page_count))
            order[self.index],order[j]=order[j],order[self.index]
            self.mutate(lambda d:d.select(order),j)
    def duplicate(self):
        self.mutate(lambda d:d.fullcopy_page(self.index,to=self.index+1 if self.index+1<d.page_count else -1),self.index+1)
    def delete(self):
        self.require()
        if self.doc.page_count<=1:
            raise ValueError("最後の1ページは削除できません。")
        if QMessageBox.question(self,"削除","現在のページを削除しますか？")==QMessageBox.StandardButton.Yes:
            self.mutate(lambda d:d.delete_page(self.index))
    def blank(self):
        self.mutate(lambda d:d.new_page(pno=self.index+1,width=595.28,height=841.89),self.index+1)
    def merge(self):
        self.require()
        paths,_=QFileDialog.getOpenFileNames(self,"PDFを現在のページの後に挿入","","PDF (*.pdf)")
        if not paths:
            return
        def insert(d):
            pos=self.index+1
            for f in paths:
                src,pw=self.read_doc(f)
                if not src:
                    raise ValueError("結合をキャンセルしました。")
                try:
                    d.insert_pdf(src,start_at=pos)
                    pos+=src.page_count
                finally:
                    src.close()
        self.mutate(insert,self.index+1)
    def image_page(self):
        self.require()
        paths,_=QFileDialog.getOpenFileNames(self,"画像を追加","","画像 (*.png *.jpg *.jpeg *.bmp *.tif *.webp)")
        if paths:
            def add(d):
                for j,f in enumerate(paths):
                    p=d.new_page(pno=self.index+1+j,width=595.28,height=841.89)
                    p.insert_image(p.rect,filename=f,keep_proportion=True)
            self.mutate(add,self.index+1)
    def extract(self):
        self.require()
        t,ok=QInputDialog.getText(self,"ページ抽出","ページ番号（例: 1,3-5）：",text=str(self.index+1))
        if not ok:
            return
        nums=parse_pages(t,self.doc.page_count)
        path,_=QFileDialog.getSaveFileName(self,"抽出先","extracted.pdf","PDF (*.pdf)")
        if path:
            with pdf.open() as out:
                for n in nums:
                    out.insert_pdf(self.doc,from_page=n,to_page=n)
                save_atomic(out,path if path.lower().endswith(".pdf") else path+".pdf",self.password)
    def split_pages(self):
        self.require()
        folder=QFileDialog.getExistingDirectory(self,"分割先フォルダ")
        if folder:
            paths=[Path(folder)/f"page_{i+1:04d}.pdf" for i in range(self.doc.page_count)]
            if any(p.exists() for p in paths):
                raise ValueError("同名ファイルが存在します。空のフォルダを選択してください。")
            for i,path in enumerate(paths):
                with pdf.open() as out:
                    out.insert_pdf(self.doc,from_page=i,to_page=i)
                    save_atomic(out,path,self.password)
            self.statusBar().showMessage("分割完了",5000)
    def remove_annotations(self):
        self.require()
        if QMessageBox.question(self,"注釈削除","現在のページの注釈をすべて削除しますか？")==QMessageBox.StandardButton.Yes:
            def remove(d):
                pg=d[self.index]
                for xref in [a.xref for a in pg.annots() or []]:
                    a=pg.load_annot(xref)
                    pg.delete_annot(a)
            self.mutate(remove)
    def search(self):
        self.require()
        t,ok=QInputDialog.getText(self,"検索","検索語：")
        if ok and t:
            self.matches=[(i,r) for i,p in enumerate(self.doc) for r in p.search_for(t)]
            self.match_index=-1
            if self.matches:
                self.next_match()
            else:
                QMessageBox.information(self,"検索","見つかりませんでした。")
    def next_match(self):
        if not self.matches:
            return
        self.match_index=(self.match_index+1)%len(self.matches)
        i,r=self.matches[self.match_index]
        self.goto(i)
        self.render([r])
        p=self.doc[i]
        v=r*p.rotation_matrix
        self.canvas.centerOn(v.x0*self.render_size[0]/p.rect.width,v.y0*self.render_size[1]/p.rect.height)
        self.statusBar().showMessage(f"検索結果 {self.match_index+1}/{len(self.matches)}")
    def metadata(self):
        self.require()
        data={k:v for k,v in self.doc.metadata.items() if k not in ("format","encryption")}
        t,ok=QInputDialog.getText(self,"文書情報","タイトル：",text=data.get("title") or "")
        if ok:
            a,ok=QInputDialog.getText(self,"文書情報","作成者：",text=data.get("author") or "")
            if ok:
                data.update(title=t,author=a)
                self.mutate(lambda d:d.set_metadata(data))
    def export_png(self):
        self.require()
        path,_=QFileDialog.getSaveFileName(self,"現在のページを画像に","page.png","PNG (*.png)")
        if path:
            if not path.lower().endswith(".png"):
                path+=".png"
            self.doc[self.index].get_pixmap(dpi=200).save(path)
    def export_text(self):
        self.require()
        path,_=QFileDialog.getSaveFileName(self,"全文のテキスト出力","document.txt","Text (*.txt)")
        if path:
            if not path.lower().endswith(".txt"):
                path+=".txt"
            Path(path).write_text("\n\n".join(p.get_text() for p in self.doc),encoding="utf-8")
    def ocr(self):
        self.require()
        if QMessageBox.question(self,"OCR","全ページを200dpiの画像に変換して検索可能な別PDFを生成します。元のベクター・リンク・フォーム等は保持されません。Tesseractの言語データが必要です。実行しますか？")!=QMessageBox.StandardButton.Yes:
            return
        lang,ok=QInputDialog.getText(self,"OCR","言語（例: jpn+eng）：",text="jpn+eng")
        if not ok:
            return
        path,_=QFileDialog.getSaveFileName(self,"OCR出力","searchable.pdf","PDF (*.pdf)")
        if not path:
            return
        with pdf.open() as out:
            for i,p in enumerate(self.doc):
                self.statusBar().showMessage(f"OCR {i+1}/{self.doc.page_count}")
                QApplication.processEvents(QtEventFlags())
                pix=p.get_pixmap(dpi=200)
                with pdf.open(stream=pix.pdfocr_tobytes(language=lang),filetype="pdf") as src:
                    out.insert_pdf(src)
            save_atomic(out,path if path.lower().endswith(".pdf") else path+".pdf",self.password)
        self.statusBar().showMessage("OCR完了",5000)
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls() and any(u.isLocalFile() and u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()
    def dropEvent(self,e):
        for url in e.mimeData().urls():
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".pdf"):
                self.guard(lambda:self.open_path(url.toLocalFile()))
                e.acceptProposedAction()
                break
    def closeEvent(self,e):
        if self.discard_ok():
            e.accept()
        else:
            e.ignore()

def QtEventFlags():
    from PySide6.QtCore import QEventLoop
    return QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents

if __name__=="__main__":
    app=QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet("QMainWindow { background: #f2f4f7; } QToolBar { padding: 5px; spacing: 5px; } QListWidget { background: #ffffff; padding: 6px; } QMenuBar { padding: 4px; }")
    window=Editor()
    window.show()
    if len(sys.argv)>1:
        window.guard(lambda:window.open_path(sys.argv[1]))
    sys.exit(app.exec())
