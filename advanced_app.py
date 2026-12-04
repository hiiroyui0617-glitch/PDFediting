"""PDFediting v0.4 desktop UI; extends the original editor."""
import sys
from pathlib import Path
import pymupdf as pdf
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QImage,QPixmap,QIcon,QColor
from PySide6.QtWidgets import (QApplication,QAbstractItemView,QListWidgetItem,QDialog,
    QVBoxLayout,QHBoxLayout,QScrollArea,QWidget,QLabel,QPushButton,QComboBox,QFileDialog,
    QInputDialog,QMessageBox,QProgressDialog,QCheckBox,QFormLayout,QSpinBox,QLineEdit)
from app import Editor, QtEventFlags
from pdf_engine import parse_pages, font_name, save_atomic
from advanced_engine import spans_at, add_text, edit_span, image_at, edit_image, stamp_pages, equation_png
from conversion import make_scan,office_to_pdf,export_word,export_excel,export_powerpoint

def qpix(pix):
    return QPixmap.fromImage(QImage(pix.samples,pix.width,pix.height,pix.stride,
                    QImage.Format.Format_RGB888).copy())

class ContinuousDialog(QDialog):
    """Render only visible pages and a small surrounding window."""
    def __init__(self,editor):
        super().__init__(editor)
        self.editor=editor
        self.setWindowTitle("連続表示 — ダブルクリックで編集ページへ")
        self.resize(1000,850)
        self.setModal(True)
        layout=QVBoxLayout(self)
        row=QHBoxLayout()
        self.scale=QComboBox()
        self.scale.addItems(["50%","75%","100%","125%","150%"])
        self.scale.setCurrentText("100%")
        row.addWidget(QLabel("表示倍率"))
        row.addWidget(self.scale)
        row.addStretch()
        close=QPushButton("閉じる")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll)
        self.labels=[]
        self.cache=set()
        self.build()
        self.scale.currentTextChanged.connect(self.build)
        self.scroll.verticalScrollBar().valueChanged.connect(self.paint_visible)
        QTimer.singleShot(0,self.jump)
    def build(self,*args):
        self.container=QWidget()
        self.container.setStyleSheet("background:#505660;")
        layout=QVBoxLayout(self.container)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignTop)
        self.factor=float(self.scale.currentText().strip("%"))/100
        self.labels=[]
        self.cache=set()
        for i,p in enumerate(self.editor.doc):
            title=QLabel(f"ページ {i+1}")
            title.setStyleSheet("color:white;")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(title)
            label=QLabel("読み込み中")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("background:white; color:#555;")
            factor=min(self.factor,1800/max(p.rect.width,p.rect.height))
            label.setFixedSize(max(1,round(p.rect.width*factor)),max(1,round(p.rect.height*factor)))
            label.mouseDoubleClickEvent=lambda event,n=i:self.edit_page(n)
            layout.addWidget(label,alignment=Qt.AlignmentFlag.AlignHCenter)
            self.labels.append(label)
        self.scroll.setWidget(self.container)
        QTimer.singleShot(0,self.paint_visible)
    def jump(self):
        self.scroll.ensureWidgetVisible(self.labels[self.editor.index],0,20)
        self.paint_visible()
    def paint_visible(self,*args):
        if not self.labels:
            return
        top=self.scroll.verticalScrollBar().value()
        height=self.scroll.viewport().height()
        wanted={i for i,label in enumerate(self.labels)
                if label.y()+label.height()>=top-height and label.y()<=top+2*height}
        for i in self.cache-wanted:
            self.labels[i].clear()
            self.labels[i].setText("ページ "+str(i+1))
        for i in wanted-self.cache:
            p=self.editor.doc[i]
            factor=self.labels[i].width()/p.rect.width
            self.labels[i].setPixmap(qpix(p.get_pixmap(matrix=pdf.Matrix(factor,factor),alpha=False)))
        self.cache=wanted
    def edit_page(self,n):
        self.editor.goto(n)
        self.accept()

class AdvancedEditor(Editor):
    def __init__(self):
        self.fontfile=None
        self.thumb_pending=[]
        self.reorder_pending=False
        super().__init__()
        self.thumb_timer=QTimer(self)
        self.thumb_timer.timeout.connect(self.next_thumb)
        self.pages.setIconSize(QSize(112,145))
        self.pages.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.pages.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.pages.setDragEnabled(True)
        self.pages.setAcceptDrops(True)
        self.pages.model().rowsMoved.connect(self.queue_reorder)
        self.pages.model().rowsInserted.connect(self.queue_reorder)
        self.pages.model().rowsRemoved.connect(self.queue_reorder)
        self.setWindowTitle("PDFediting v0.4")
    def build_actions(self):
        super().build_actions()
        self.mode.addItems(["文字を移動","文字サイズ・書式変更","画像を移動","画像サイズ変更","画像を置換","数式を追加","フォーム入力"])
        menu=self.menuBar().addMenu("高度な編集")
        self.action(menu,"フォントファイルを選択",self.choose_font)
        self.action(menu,"標準フォントに戻す",self.reset_font)
        self.action(menu,"ヘッダー・フッター・ページ番号",self.stamp)
        self.action(menu,"全ページの文字検索・置換",self.replace_all)
        view=self.menuBar().addMenu("連続表示")
        self.action(view,"全ページをスクロール表示",self.continuous,"Ctrl+L")
        self.action(view,"ページ番号へ移動",self.jump,"Ctrl+G")
        cv=self.menuBar().addMenu("Office・スキャン")
        self.action(cv,"Office → PDF",self.import_office)
        self.action(cv,"PDF → Word",lambda:self.export_office("docx"))
        self.action(cv,"PDF → Excel（表抽出）",lambda:self.export_office("xlsx"))
        self.action(cv,"PDF → PowerPoint（画像スライド）",lambda:self.export_office("pptx"))
        self.action(cv,"スキャン補正・高解像度OCR",self.scan_dialog)
        self.action(cv,"PDF軽量化（可逆圧縮）",self.compress)
    def title(self):
        super().title()
        self.setWindowTitle(self.windowTitle()+" v0.4")
    def refresh(self):
        self.thumb_timer.stop()
        super().refresh()
        for i in range(self.pages.count()):
            self.pages.item(i).setData(Qt.ItemDataRole.UserRole,i)
            self.pages.item(i).setSizeHint(QSize(150,158))
        self.thumb_pending=sorted(range(self.pages.count()),key=lambda i:abs(i-self.index))
        self.thumb_timer.start(15)
    def next_thumb(self):
        if not self.session or not self.thumb_pending:
            self.thumb_timer.stop()
            return
        if self.reorder_pending:
            return
        n=self.thumb_pending.pop(0)
        item=self.pages.item(n)
        if not item or item.data(Qt.ItemDataRole.UserRole)!=n:
            return
        try:
            p=self.doc[n]
            scale=min(112/p.rect.width,140/p.rect.height)
            item.setIcon(QIcon(qpix(p.get_pixmap(matrix=pdf.Matrix(scale,scale),alpha=False))))
        except Exception:
            pass
    def queue_reorder(self,*args):
        if not self.reorder_pending and not self.pages.signalsBlocked():
            self.reorder_pending=True
            QTimer.singleShot(0,self.reorder)
    def reorder(self):
        self.reorder_pending=False
        if not self.session:
            return
        order=[self.pages.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.pages.count())]
        if len(order)!=self.doc.page_count or set(order)!=set(range(self.doc.page_count)):
            self.refresh()
            return
        if order!=list(range(len(order))):
            selected=self.pages.currentRow()
            self.guard(lambda:self.mutate(lambda d:d.select(order),max(0,selected)))
    def choose_font(self):
        f,_=QFileDialog.getOpenFileName(self,"フォント選択",str(Path("C:/Windows/Fonts")),"フォント (*.ttf *.otf)")
        if f:
            pdf.Font(fontfile=f)
            self.fontfile=f
            self.statusBar().showMessage("選択フォント："+Path(f).name,5000)
    def reset_font(self):
        self.fontfile=None
        self.statusBar().showMessage("標準フォントに変更しました。",3000)
    def continuous(self):
        self.require()
        ContinuousDialog(self).exec()
    def jump(self):
        self.require()
        n,ok=QInputDialog.getInt(self,"ページ移動","ページ番号",self.index+1,1,self.doc.page_count)
        if ok:self.goto(n-1)
    def selection_points(self,coords):
        p=self.doc[self.index]
        w,h=self.render_size
        x1,y1,x2,y2=coords
        a=pdf.Point(x1*p.rect.width/w,y1*p.rect.height/h)*p.derotation_matrix
        b=pdf.Point(x2*p.rect.width/w,y2*p.rect.height/h)*p.derotation_matrix
        bounds=p.rect*p.derotation_matrix
        return p,a,b,pdf.Rect(a,b).normalize()&bounds,bounds
    def apply_selection(self,coords):
        mode=self.mode.currentText()
        advanced=["文字を移動","文字サイズ・書式変更","画像を移動","画像サイズ変更",
                  "画像を置換","数式を追加","フォーム入力","文字を追加","既存文字を置換"]
        if mode not in advanced:
            return super().apply_selection(coords)
        self.require()
        p,a,b,r,bounds=self.selection_points(coords)
        if not bounds.contains(a):
            return
        if mode=="文字を追加":
            if r.is_empty or min(r.width,r.height)<2:
                raise ValueError("文字を入れる範囲をドラッグしてください。")
            t,ok=QInputDialog.getMultiLineText(self,"文字追加","入力文字：")
            if ok and t:
                self.mutate(lambda d:add_text(d[self.index],r,t,self.size.value(),self.color,self.fontfile,rotate=p.rotation))
            return
        if mode in ("文字を移動","文字サイズ・書式変更","既存文字を置換"):
            items=spans_at(p,a)
            if not items:
                raise ValueError("横書き文字をクリックしてください。")
            s=items[0]
            text=s["text"]
            origin=None
            size=None
            color=None
            if mode=="文字を移動":
                if ((b.x-a.x)**2+(b.y-a.y)**2)**.5<1:
                    raise ValueError("文字から移動先へドラッグしてください。")
                origin=pdf.Point(s["origin"])+(b-a)
            elif mode=="文字サイズ・書式変更":
                size,ok=QInputDialog.getDouble(self,"書式","文字サイズ (pt)",s["size"],4,150,1)
                if not ok:return
                color=self.color
            else:
                text,ok=QInputDialog.getText(self,"置換","文字：",text=text)
                if not ok or text==s["text"]:return
            self.mutate(lambda d:edit_span(d[self.index],s,text,origin,size,color,self.fontfile))
            return
        if mode.startswith("画像"):
            item=image_at(p,a)
            old=pdf.Rect(item["bbox"])
            replacement=None
            if mode=="画像を移動":
                delta=b-a
                if (delta.x**2+delta.y**2)**.5<1:
                    raise ValueError("画像から移動先へドラッグしてください。")
                dest=pdf.Rect(old.x0+delta.x,old.y0+delta.y,old.x1+delta.x,old.y1+delta.y)
            elif mode=="画像サイズ変更":
                percent,ok=QInputDialog.getInt(self,"画像サイズ","拡大率 (%)",100,5,500)
                if not ok:return
                dest=pdf.Rect(old.x0,old.y0,old.x0+old.width*percent/100,old.y0+old.height*percent/100)
            else:
                replacement,_=QFileDialog.getOpenFileName(self,"置換画像","","画像 (*.png *.jpg *.jpeg *.bmp *.webp)")
                if not replacement:return
                dest=old
            self.mutate(lambda d:edit_image(d[self.index],item,dest,replacement))
            return
        if mode=="数式を追加":
            if r.is_empty or min(r.width,r.height)<2:
                raise ValueError("数式の範囲をドラッグしてください。")
            expr,ok=QInputDialog.getText(self,"数式","LaTeX形式（例: "+r"\frac{a}{b}+\sqrt{x}"+"）")
            if ok and expr:
                data=equation_png(expr,self.size.value(),self.color)
                self.mutate(lambda d:d[self.index].insert_image(r,stream=data,keep_proportion=True,rotate=p.rotation))
            return
        if mode=="フォーム入力":
            widgets=[w for w in p.widgets() or [] if w.rect.contains(a)]
            if not widgets:
                raise ValueError("入力可能なフォーム欄をクリックしてください。")
            w=widgets[0]
            if w.field_flags & 1:
                raise ValueError("読み取り専用フォームです。")
            if w.field_type==pdf.PDF_WIDGET_TYPE_TEXT:
                value,ok=QInputDialog.getText(self,"フォーム",w.field_name,text=str(w.field_value or ""))
            elif w.field_type in (pdf.PDF_WIDGET_TYPE_COMBOBOX,pdf.PDF_WIDGET_TYPE_LISTBOX):
                choices=[str(x) for x in w.choice_values or []]
                value,ok=QInputDialog.getItem(self,"フォーム",w.field_name,choices,0,False)
            elif w.field_type in (pdf.PDF_WIDGET_TYPE_CHECKBOX,pdf.PDF_WIDGET_TYPE_RADIOBUTTON):
                value=w.on_state() if str(w.field_value)=="Off" else "Off"
                ok=True
            else:
                raise ValueError("このフォームの種類は未対応です。")
            if ok:
                xref=w.xref
                def change(d):
                    pg=d[self.index]
                    field=pg.load_widget(xref)
                    field.field_value=value
                    field.update()
                self.mutate(change)
    def stamp(self):
        self.require()
        t,ok=QInputDialog.getText(self,"ヘッダー・フッター","文字（{page}=ページ番号、{total}=総数）",text="{page} / {total}")
        if not ok or not t:return
        pos,ok=QInputDialog.getItem(self,"位置","配置",["上左","上中央","上右","下左","下中央","下右"],4,False)
        if not ok:return
        nums,ok=QInputDialog.getText(self,"対象ページ","範囲（例 1-5）",text=f"1-{self.doc.page_count}")
        if ok:
            indices=parse_pages(nums,self.doc.page_count)
            self.mutate(lambda d:stamp_pages(d,indices,t,pos,self.size.value(),self.color,self.fontfile))
    def replace_all(self):
        self.require()
        old,ok=QInputDialog.getText(self,"一括置換","検索文字（大文字・小文字を区別）")
        if not ok or not old:return
        new,ok=QInputDialog.getText(self,"一括置換","置換文字")
        if not ok:return
        count=sum(s["text"].count(old) for p in self.doc for b in p.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"] for l in b.get("lines",[]) if tuple(l["dir"])==(1.,0.) for s in l["spans"])
        if not count:
            raise ValueError("該当文字がありません。複数文字ブロックをまたぐ検索は対象外です。")
        if QMessageBox.question(self,"確認",f"{count}箇所を置換します。元のフォントや字間が変わる場合があります。")==QMessageBox.StandardButton.Yes:
            def change(d):
                for p in d:
                    spans=[s for b in p.get_text("dict",flags=pdf.TEXTFLAGS_TEXT)["blocks"] for l in b.get("lines",[]) if tuple(l["dir"])==(1.,0.) for s in l["spans"] if old in s["text"]]
                    for s in spans:
                        edit_span(p,s,s["text"].replace(old,new),fontfile=self.fontfile)
            self.mutate(change)
    def import_office(self):
        src,_=QFileDialog.getOpenFileName(self,"Officeファイル","","Office (*.docx *.doc *.xlsx *.xls *.pptx *.ppt *.odt *.ods *.odp)")
        if not src:return
        if QMessageBox.question(self,"確認","信頼できるOfficeファイルのみ変換してください。外部リンク等はOffice側の設定に従います。続けますか？")!=QMessageBox.StandardButton.Yes:return
        dest,_=QFileDialog.getSaveFileName(self,"PDF保存",str(Path(src).with_suffix(".pdf")),"PDF (*.pdf)")
        if dest:
            if not dest.lower().endswith(".pdf"):dest+=".pdf"
            office_to_pdf(src,dest)
            QMessageBox.information(self,"完了","変換しました。")
    def export_office(self,ext):
        self.require()
        layout=None
        if ext=="docx":
            layout,ok=QInputDialog.getItem(self,"Word変換","変換方式",["レイアウト優先（編集可能・近似）","テキスト優先"],0,False)
            if not ok:return
        if self.password and QMessageBox.question(self,"注意","Office出力はパスワード保護されません。続けますか？")!=QMessageBox.StandardButton.Yes:return
        path,_=QFileDialog.getSaveFileName(self,"出力","converted."+ext,f"Office (*.{ext})")
        if not path:return
        if not path.lower().endswith("."+ext):path+="."+ext
        if ext=="docx":
            export_word(self.doc,path,layout)
            msg="Wordに変換しました。複雑なレイアウト・数式等は近似になります。"
        elif ext=="xlsx":
            n=export_excel(self.doc,path)
            msg=f"{n} 個の表を抽出しました。画像内の表は対象外です。"
        else:
            export_powerpoint(self.doc,path)
            msg="各ページを画像としてスライド化しました。"
        QMessageBox.information(self,"完了",msg)
    def scan_dialog(self):
        self.require()
        dialog=QDialog(self)
        dialog.setWindowTitle("スキャン補正・OCR")
        layout=QFormLayout(dialog)
        mode=QComboBox()
        mode.addItems(["白黒","グレースケール","カラー補正","補正なし"])
        dpi=QComboBox()
        dpi.addItems(["150","200","300","400","600"])
        dpi.setCurrentText("300")
        deskew=QCheckBox("軽度の傾きを自動補正")
        deskew.setChecked(True)
        ocr=QCheckBox("検索可能な文字層を生成")
        ocr.setChecked(True)
        lang=QLineEdit("jpn+eng")
        tess=QLineEdit()
        tess.setPlaceholderText("空欄なら環境変数 TESSDATA_PREFIX")
        choose=QPushButton("tessdata フォルダ選択")
        choose.clicked.connect(lambda:tess.setText(QFileDialog.getExistingDirectory(dialog,"言語データ")))
        keep=QCheckBox("既に文字があるページ（30文字以上）は変更しない")
        keep.setChecked(True)
        pages=QLineEdit(f"1-{self.doc.page_count}")
        layout.addRow("対象ページ",pages)
        layout.addRow("画像補正",mode)
        layout.addRow("解像度 (dpi)",dpi)
        layout.addRow(deskew)
        layout.addRow(ocr)
        layout.addRow("OCR言語",lang)
        layout.addRow("言語データ",tess)
        layout.addRow(choose)
        layout.addRow(keep)
        layout.addRow(QLabel("別PDFとして保存します。処理対象ページは画像化されます。"))
        run=QPushButton("実行")
        run.clicked.connect(dialog.accept)
        layout.addRow(run)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        nums=parse_pages(pages.text(),self.doc.page_count)
        if ocr.isChecked() and not lang.text().strip():
            raise ValueError("OCR言語を指定してください。")
        path,_=QFileDialog.getSaveFileName(self,"出力","scanned.pdf","PDF (*.pdf)")
        if not path:return
        if not path.lower().endswith(".pdf"):path+=".pdf"
        progress=QProgressDialog("処理中…","キャンセル",0,len(nums),self)
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setMinimumDuration(0)
        def step(i,n):
            progress.setValue(i)
            QApplication.processEvents()
            if progress.wasCanceled():raise RuntimeError("処理をキャンセルしました。")
        try:
            make_scan(self.doc,nums,path,mode.currentText(),int(dpi.currentText()),deskew.isChecked(),
                      lang.text().strip() if ocr.isChecked() else None,tess.text().strip() or None,
                      keep.isChecked(),self.password,step)
            progress.setValue(len(nums))
        finally:
            progress.close()
        QMessageBox.information(self,"完了","スキャン補正PDFを保存しました。")
    def compress(self):
        self.require()
        path,_=QFileDialog.getSaveFileName(self,"軽量化PDF","compressed.pdf","PDF (*.pdf)")
        if not path:return
        if not path.lower().endswith(".pdf"):path+=".pdf"
        # Lossless cleanup/deflate; do not rasterize or degrade text.
        save_atomic(self.doc,path,self.password)
        QMessageBox.information(self,"完了","不要オブジェクトの整理と可逆圧縮を行いました。画像は再圧縮していません。")

def main():
    app=QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet("QMainWindow { background:#f5f6f8; } QToolBar { padding:5px; spacing:5px; } QListWidget { background:white; padding:4px; } QListWidget::item:selected { background:#dbeafe; color:#142c55; } QMenuBar { padding:4px; }")
    window=AdvancedEditor()
    window.show()
    if len(sys.argv)>1:
        window.guard(lambda:window.open_path(sys.argv[1]))
    return app.exec()

if __name__=="__main__":
    sys.exit(main())
