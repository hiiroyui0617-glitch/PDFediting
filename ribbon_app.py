"""PDFediting 1.0 - Office-inspired ribbon and on-page text editing."""
import sys
from pathlib import Path
import pymupdf as pdf
from PySide6.QtCore import Qt,QSize,Signal,QPointF,QRectF
from PySide6.QtGui import QColor,QFont,QPen,QBrush,QKeySequence,QAction,QIcon,QPixmap,QPainter,QTextCharFormat,QTextCursor
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QTabWidget,
    QToolButton,QLabel,QFrame,QComboBox,QSpinBox,QDoubleSpinBox,QColorDialog,QMessageBox,
    QPlainTextEdit,QGraphicsView,QToolBar,QStyle,QScrollArea,QPushButton,QSizePolicy)
from office_widgets import RichEditor,EquationDialog
from app import Canvas
from advanced_app import AdvancedEditor
from text_objects import DEFAULT,box_list,box_at,put_box,delete_box,paragraph_at,replace_paragraph

class InlineEditor(QPlainTextEdit):
    apply_requested=Signal()
    cancel_requested=Signal()
    def keyPressEvent(self,e):
        if e.key()==Qt.Key.Key_Escape:
            self.cancel_requested.emit()
        elif e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and e.modifiers()&Qt.KeyboardModifier.ControlModifier:
            self.apply_requested.emit()
        else:
            super().keyPressEvent(e)

class OfficeCanvas(Canvas):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner
        self.setBackgroundBrush(QColor("#e4e9f0"))
        self.setFrameShape(QFrame.Shape.NoFrame)
    def mousePressEvent(self,e):
        if self.owner.draft is not None:
            QGraphicsView.mousePressEvent(self,e)
        else:
            super().mousePressEvent(e)
    def mouseMoveEvent(self,e):
        if self.owner.draft is not None:
            QGraphicsView.mouseMoveEvent(self,e)
        else:
            super().mouseMoveEvent(e)
    def mouseReleaseEvent(self,e):
        if self.owner.draft is not None:
            QGraphicsView.mouseReleaseEvent(self,e)
        else:
            super().mouseReleaseEvent(e)
    def mouseDoubleClickEvent(self,e):
        if self.owner.draft is None and self.mode in ("文章編集","テキストボックス","オブジェクト選択"):
            self.start=None
            self.band.hide()
            pt=self.mapToScene(e.position().toPoint())
            self.owner.guard(lambda:self.owner.double_click(pt))
            e.accept()
        else:
            QGraphicsView.mouseDoubleClickEvent(self,e)
    def keyPressEvent(self,e):
        if self.owner.draft is None and e.key()==Qt.Key.Key_Delete and self.owner.selected_id:
            self.owner.guard(self.owner.delete_selected)
            e.accept()
        else:
            super().keyPressEvent(e)

def glyph_icon(glyph):
    pix=QPixmap(40,40)
    pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QColor("#233c64"))
    f=QFont("Segoe UI Symbol",19)
    f.setBold(True)
    p.setFont(f)
    p.drawText(pix.rect(),Qt.AlignmentFlag.AlignCenter,glyph)
    p.end()
    return QIcon(pix)

class RibbonEditor(AdvancedEditor):
    def __init__(self):
        self.draft=None
        self.selected_id=None
        self.selection_page=-1
        self.overlay=[]
        self._setting_style=False
        self.style_data={**DEFAULT}
        super().__init__()
        self.setWindowTitle("PDFediting 1.1")
        self.resize(1450,920)
        self.setMinimumSize(780,560)
        # Replace only the canvas; retain page list, history and v0.4 tools.
        old=self.canvas
        splitter=self.pages.parentWidget()
        self.canvas=OfficeCanvas(self)
        self.canvas.selected.connect(self.selection)
        splitter.replaceWidget(1,self.canvas)
        old.deleteLater()
        self.mode.currentTextChanged.connect(self.canvas.set_mode)
        self.canvas.set_mode(self.mode.currentText())
        self.set_tool("文章編集")
        self.statusBar().showMessage("PDFを開いて、文章をクリックすると直接編集できます。")
    def build_actions(self):
        super().build_actions()
        self.mode.addItems(["文章編集","テキストボックス","オブジェクト選択"])
        self.legacy_actions={}
        self.tool_buttons=[]
        for root in self.menuBar().actions():
            if root.menu():
                for a in root.menu().actions():
                    if not a.isSeparator():
                        self.legacy_actions[a.text()]=a
                        self.addAction(a)
        self.menuBar().hide()
        for bar in self.findChildren(QToolBar):
            bar.hide()
        central=self.takeCentralWidget()
        shell=QWidget()
        outer=QVBoxLayout(shell)
        outer.setContentsMargins(0,0,0,0)
        outer.setSpacing(0)
        top=QFrame()
        top.setObjectName("quickbar")
        quick=QHBoxLayout(top)
        quick.setContentsMargins(14,5,14,5)
        brand=QLabel("PDFediting")
        brand.setObjectName("brand")
        quick.addWidget(brand)
        for name in ("開く","保存","元に戻す","やり直す"):
            a=self.legacy_actions[name]
            if name in ("開く","保存"):
                a.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton if name=="開く" else QStyle.StandardPixmap.SP_DialogSaveButton))
            else:
                a.setIcon(glyph_icon("↶" if name=="元に戻す" else "↷"))
            b=QToolButton()
            b.setDefaultAction(a)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            b.setIconSize(QSize(20,20))
            quick.addWidget(b)
        quick.addStretch()
        self.ribbon_hidden=False
        self.ribbon_toggle=QToolButton()
        self.ribbon_toggle.setText("リボンを折りたたむ  ⌃")
        self.ribbon_toggle.setToolTip("Ctrl+F1 で切り替え")
        self.ribbon_toggle.clicked.connect(self.toggle_ribbon)
        quick.addWidget(self.ribbon_toggle)
        toggle=QAction("リボンの表示切替",self)
        toggle.setShortcut(QKeySequence("Ctrl+F1"))
        toggle.triggered.connect(self.toggle_ribbon)
        self.addAction(toggle)
        self.quick_hint=QLabel("ローカル編集  •  v1.1")
        quick.addWidget(self.quick_hint)
        outer.addWidget(top)
        self.tabs=QTabWidget()
        self.tabs.setObjectName("ribbon")
        self.tabs.setDocumentMode(True)
        outer.addWidget(self.tabs)
        self._tab_layout={}
        for name in ("ファイル","ホーム","挿入","ページ","校閲","表示","変換","詳細"):
            sc=QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            sc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            panel=QWidget()
            h=QHBoxLayout(panel)
            h.setContentsMargins(8,4,8,4)
            h.setSpacing(7)
            h.setAlignment(Qt.AlignmentFlag.AlignLeft)
            sc.setWidget(panel)
            self.tabs.addTab(sc,name)
            self._tab_layout[name]=h
        self.group("ファイル","文書",[("新規PDF","＋"),("開く","▱"),("保存","▣"),("名前を付けて保存","⇩"),("パスワード付き保存","◈"),("文書情報","ⓘ")])
        self.group("ホーム","編集",[("文章編集","Aa","tool"),("オブジェクト選択","↖","tool"),("文字をコピー","▤","tool"),("選択文字を編集","✎",self.edit_selected),("削除","×",self.delete_selected)])
        self.format_group()
        self.group("ホーム","変更",[("確定","✓",self.commit_draft),("キャンセル","×",self.cancel_draft),("文字検索","⌕"),("全ページの文字検索・置換","⇄")])
        self.group("詳細","従来の編集ツール",[("既存文字を置換","Aa","tool"),("文字を移動","↔","tool"),("文字サイズ・書式変更","A","tool"),("文字を追加","T","tool"),("フォントファイルを選択","F"),("標準フォントに戻す","↺")])
        self.group("挿入","テキスト・図",[("テキストボックス","T","tool"),("画像を追加","▧","tool"),("数式を追加","∑","tool"),("四角形","□","tool"),("線","╱","tool"),("コメント","▤","tool"),("ヘッダー・フッター・ページ番号","#")])
        self.group("挿入","画像の編集",[("画像を移動","↔","tool"),("画像サイズ変更","↗","tool"),("画像を置換","⇄","tool")])
        self.group("ページ","ページ操作",[("空白ページ追加","＋"),("複製","▤"),("削除","×"),("左90°回転","↶"),("右90°回転","↷"),("上へ移動","↑"),("下へ移動","↓")])
        self.group("ページ","整理",[("PDFを挿入・結合","＋"),("画像をページとして追加","▧"),("ページ抽出","⇥"),("ページごとに分割","▥"),("トリミング","⌗","tool")])
        self.group("校閲","注釈",[("ハイライト","▰","tool"),("下線","U","tool"),("取り消し線","S","tool"),("コメント","▤","tool"),("注釈を削除（現在のページ）","×"),("フォーム入力","☑","tool")])
        self.group("校閲","保護",[("白塗り（重ね描き）","□","tool"),("墨消し（内容削除）","■","tool"),("パスワード付き保存","◈")])
        self.group("表示","ページ・ズーム",[("閲覧","✥","tool"),("前のページ","←",lambda:self.goto(self.index-1)),("次のページ","→",lambda:self.goto(self.index+1)),("ページ番号へ移動","#"),("全ページをスクロール表示","▥"),("拡大","＋"),("縮小","−"),("幅に合わせる","↔")])
        self.group("変換","Office",[("Office → PDF","⇩"),("PDF → Word","W"),("PDF → Excel（表抽出）","X"),("PDF → PowerPoint（画像スライド）","P")])
        self.group("変換","画像・スキャン",[("PNG画像として出力","▧"),("テキストとして出力","T"),("スキャン補正・高解像度OCR","⌕"),("検索可能PDF（OCR・別ファイル）","T"),("PDF軽量化（可逆圧縮）","⇲")])
        self.tabs.setCurrentIndex(1)
        self.tabs.setFixedHeight(163)
        self.tabs.tabBar().tabBarDoubleClicked.connect(lambda _:self.toggle_ribbon())
        self.tabs.tabBar().tabBarClicked.connect(self.open_ribbon_tab)
        eq=QAction("数式を挿入",self)
        eq.setShortcut(QKeySequence("Alt+="))
        eq.triggered.connect(self.equation_shortcut)
        self.addAction(eq)
        # Editing banner with explicit current mode and keyboard instructions.
        info=QFrame()
        info.setObjectName("infobar")
        inf=QHBoxLayout(info)
        inf.setContentsMargins(14,5,14,5)
        self.mode_label=QLabel("文章編集")
        self.mode_label.setObjectName("modeLabel")
        self.help_label=QLabel("文章をクリックして編集")
        inf.addWidget(self.mode_label)
        inf.addWidget(self.help_label,1)
        self.apply_button=QPushButton("確定  Ctrl+Enter")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self.commit_draft)
        self.cancel_button=QPushButton("キャンセル  Esc")
        self.cancel_button.clicked.connect(self.cancel_draft)
        inf.addWidget(self.apply_button)
        inf.addWidget(self.cancel_button)
        self.apply_button.hide()
        self.cancel_button.hide()
        outer.addWidget(info)
        outer.addWidget(central,1)
        self.setCentralWidget(shell)
        self.mode.currentTextChanged.connect(self.tool_changed)
    def toggle_ribbon(self,*args):
        self.ribbon_hidden=not self.ribbon_hidden
        self.tabs.setFixedHeight(self.tabs.tabBar().sizeHint().height()+3 if self.ribbon_hidden else 163)
        self.ribbon_toggle.setText("リボンを表示  ⌄" if self.ribbon_hidden else "リボンを折りたたむ  ⌃")
    def open_ribbon_tab(self,index):
        if self.ribbon_hidden:
            self.toggle_ribbon()
    def equation_shortcut(self):
        if self.draft is not None:
            self.commit_draft()
            if self.draft is not None:return
        self.set_tool("数式を追加")
        self.help_label.setText("数式を配置する範囲をドラッグしてください。")
    def group_frame(self,tab,title):
        frame=QFrame()
        frame.setObjectName("ribbonGroup")
        v=QVBoxLayout(frame)
        v.setContentsMargins(7,3,7,2)
        v.setSpacing(2)
        h=QHBoxLayout()
        h.setSpacing(3)
        v.addLayout(h,1)
        label=QLabel(title)
        label.setObjectName("groupTitle")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(label)
        self._tab_layout[tab].addWidget(frame)
        return h
    def group(self,tab,title,items):
        h=self.group_frame(tab,title)
        for entry in items:
            name,glyph=entry[:2]
            custom=entry[2] if len(entry)>2 else None
            button=QToolButton()
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(26,26))
            button.setMinimumWidth(62)
            if custom=="tool":
                button.setText(name)
                button.setIcon(glyph_icon(glyph))
                button.setCheckable(True)
                self.tool_buttons.append((name,button))
                button.clicked.connect(lambda checked=False,n=name:self.set_tool(n))
            elif custom is not None:
                button.setText(name)
                button.setIcon(glyph_icon(glyph))
                if name in ("確定","キャンセル"):
                    button.clicked.connect(lambda checked=False,fn=custom:fn())
                else:
                    button.clicked.connect(lambda checked=False,fn=custom:self.guard(fn))
            elif name in self.legacy_actions:
                a=self.legacy_actions[name]
                if a.icon().isNull():
                    a.setIcon(glyph_icon(glyph))
                button.setDefaultAction(a)
            else:
                continue
            h.addWidget(button)
    def format_group(self):
        h=self.group_frame("ホーム","フォント・段落")
        v=QVBoxLayout()
        first=QHBoxLayout()
        self.family=QComboBox()
        self.family.addItems(["自動","游ゴシック","メイリオ","ＭＳ ゴシック","Helvetica","Times","Courier"])
        self.family.setMinimumWidth(105)
        self.font_size=QDoubleSpinBox()
        self.font_size.setRange(4,144)
        self.font_size.setDecimals(1)
        self.font_size.setValue(12)
        self.font_size.setSuffix(" pt")
        first.addWidget(self.family)
        first.addWidget(self.font_size)
        v.addLayout(first)
        second=QHBoxLayout()
        self.bold_btn=QToolButton()
        self.bold_btn.setText("B")
        self.bold_btn.setCheckable(True)
        self.bold_btn.setStyleSheet("font-weight:bold;")
        self.italic_btn=QToolButton()
        self.italic_btn.setText("I")
        self.italic_btn.setCheckable(True)
        self.italic_btn.setStyleSheet("font-style:italic;")
        self.color_btn=QToolButton()
        self.color_btn.setText("文字色")
        self.align_combo=QComboBox()
        self.align_combo.addItems(["左揃え","中央揃え","右揃え"])
        self.underline_btn=QToolButton()
        self.underline_btn.setText("U")
        self.sub_btn=QToolButton()
        self.sub_btn.setText("x₂")
        self.super_btn=QToolButton()
        self.super_btn.setText("x²")
        for button,kind,key in [(self.underline_btn,"underline","Ctrl+U"),(self.sub_btn,"sub","Ctrl+="),(self.super_btn,"super","Ctrl+Shift+=")]:
            button.setCheckable(True)
            button.setToolTip(key)
            button.clicked.connect(lambda checked=False,k=kind:self.toggle_character(k))
        for w in (self.bold_btn,self.italic_btn,self.underline_btn,self.sub_btn,self.super_btn,self.color_btn,self.align_combo):
            second.addWidget(w)
        v.addLayout(second)
        third=QHBoxLayout()
        self.box_width=QSpinBox()
        self.box_height=QSpinBox()
        for w in (self.box_width,self.box_height):
            w.setRange(10,10000)
            w.setSuffix(" pt")
            w.setEnabled(False)
        third.addWidget(QLabel("幅"))
        third.addWidget(self.box_width)
        third.addWidget(QLabel("高"))
        third.addWidget(self.box_height)
        v.addLayout(third)
        h.addLayout(v)
        self.family.currentTextChanged.connect(self.format_changed)
        self.font_size.valueChanged.connect(self.format_changed)
        self.bold_btn.clicked.connect(lambda checked=False:self.toggle_character("bold"))
        self.italic_btn.clicked.connect(lambda checked=False:self.toggle_character("italic"))
        self.align_combo.currentIndexChanged.connect(self.format_changed)
        self.color_btn.clicked.connect(self.pick_text_color)
        self.box_width.valueChanged.connect(self.resize_draft)
        self.box_height.valueChanged.connect(self.resize_draft)
    def toggle_character(self,kind):
        if self.draft is None and self.selected_box():
            self.edit_selected()
        if self.draft is not None:
            editor=self.draft["editor"]
            editor.toggle(kind)
            editor.setFocus()
            self.sync_character(editor.currentCharFormat())
        elif kind in ("bold","italic"):
            self.style_data[kind]=self.bold_btn.isChecked() if kind=="bold" else self.italic_btn.isChecked()
        else:
            self.statusBar().showMessage("文章またはテキストボックスを編集してから使用してください。")
    def sync_character(self,fmt):
        self._setting_style=True
        try:
            self.bold_btn.setChecked(fmt.fontWeight()>=QFont.Weight.Bold)
            self.italic_btn.setChecked(fmt.fontItalic())
            self.underline_btn.setChecked(fmt.fontUnderline())
            self.sub_btn.setChecked(fmt.verticalAlignment()==QTextCharFormat.VerticalAlignment.AlignSubScript)
            self.super_btn.setChecked(fmt.verticalAlignment()==QTextCharFormat.VerticalAlignment.AlignSuperScript)
        finally:
            self._setting_style=False
    def set_tool(self,name):
        if self.draft is not None:
            self.statusBar().showMessage("先に編集中の文章を確定またはキャンセルしてください。")
            self.tool_changed(self.mode.currentText())
            return
        self.mode.setCurrentText(name)
        self.canvas.set_mode(name)
        self.tool_changed(name)
    def tool_changed(self,name):
        if not hasattr(self,"mode_label"):return
        self.mode_label.setText(name)
        for mode,button in self.tool_buttons:
            button.setChecked(mode==name)
        hints={"文章編集":"既存の文章をクリックして編集。テキストボックスはダブルクリック。",
               "テキストボックス":"ページ上でドラッグして新しい枠を作成。",
               "オブジェクト選択":"枠をクリック、ドラッグで移動。右下の■をドラッグしてサイズ変更。"}
        self.help_label.setText(hints.get(name,"ページ上で対象をクリックまたはドラッグしてください。"))
        if name not in hints:
            self.selected_id=None
            self.clear_overlay()
    def guard(self,fn):
        if self.draft is not None:
            self.statusBar().showMessage("編集中です。確定（Ctrl+Enter）またはキャンセル（Esc）してください。")
            return
        super().guard(fn)
    def title(self):
        name=Path(self.path).name if self.path else "新規PDF"
        self.setWindowTitle(("＊" if self.dirty else "")+name+" — PDFediting 1.1")
    def load_session(self,doc,path=None,password=None):
        self.selected_id=None
        self.selection_page=-1
        super().load_session(doc,path,password)
        self.set_tool("文章編集")
    def goto(self,i):
        if self.draft is not None:
            self.pages.blockSignals(True)
            self.pages.setCurrentRow(self.index)
            self.pages.blockSignals(False)
            self.statusBar().showMessage("文章の編集を確定またはキャンセルしてください。")
            return
        self.selected_id=None
        super().goto(i)
    def queue_reorder(self,*args):
        if self.draft is not None:
            return
        super().queue_reorder(*args)
    def render(self,marks=None):
        if self.draft is not None:
            return
        self.overlay=[]
        super().render(marks)
        self.draw_selection()
    def clear_overlay(self):
        scene=self.canvas.scene()
        for item in self.overlay:
            if item.scene()==scene:
                scene.removeItem(item)
        self.overlay=[]
    def scene_rect(self,r):
        p=self.doc[self.index]
        r=pdf.Rect(r)*p.rotation_matrix
        w,h=self.render_size
        return QRectF(r.x0*w/p.rect.width,r.y0*h/p.rect.height,r.width*w/p.rect.width,r.height*h/p.rect.height)
    def selected_box(self):
        if self.session and self.selection_page==self.index and self.selected_id:
            return next((b for b in box_list(self.doc[self.index]) if b["id"]==self.selected_id),None)
        return None
    def draw_selection(self):
        self.clear_overlay()
        b=self.selected_box()
        if not b:return
        r=self.scene_rect(b["rect"])
        s=self.canvas.scene()
        pen=QPen(QColor("#1463d7"))
        pen.setWidthF(1.6)
        pen.setCosmetic(True)
        rect=s.addRect(r,pen,QBrush(Qt.BrushStyle.NoBrush))
        rect.setZValue(10)
        self.overlay.append(rect)
        for x,y in [(r.left(),r.top()),(r.right(),r.top()),(r.left(),r.bottom()),(r.right(),r.bottom())]:
            item=s.addRect(QRectF(x-4,y-4,8,8),pen,QBrush(QColor("#ffffff")))
            item.setZValue(11)
            self.overlay.append(item)
        self.help_label.setText("選択中：ドラッグで移動、右下の■でサイズ変更、ダブルクリックで編集、Deleteで削除。")
    def select_box(self,b):
        self.selected_id=b["id"]
        self.selection_page=self.index
        self.set_style(b["style"])
        self.draw_selection()
    def set_style(self,data):
        self._setting_style=True
        try:
            self.style_data={**DEFAULT,**data}
            self.family.setCurrentText(self.style_data["family"])
            self.font_size.setValue(self.style_data["size"])
            self.bold_btn.setChecked(self.style_data["bold"])
            self.italic_btn.setChecked(self.style_data["italic"])
            self.align_combo.setCurrentIndex(self.style_data["align"])
            self.update_color_button()
            self.size.setValue(round(self.style_data["size"]))
            self.color=tuple(self.style_data["color"])
        finally:
            self._setting_style=False
    def update_color_button(self):
        c=QColor.fromRgbF(*self.style_data["color"])
        self.color_btn.setStyleSheet("border-bottom:3px solid "+c.name()+";")
    def format_changed(self,*args):
        if self._setting_style:return
        self.style_data.update(family=self.family.currentText(),size=self.font_size.value(),
              bold=self.bold_btn.isChecked(),italic=self.italic_btn.isChecked(),align=self.align_combo.currentIndex())
        self.size.setValue(round(self.font_size.value()))
        if self.draft is not None:
            editor=self.draft["editor"]
            fmt=QTextCharFormat()
            sender=self.sender()
            if sender==self.family:
                fmt.setFontFamilies([self.qt_family()])
            elif sender==self.font_size:
                fmt.setFontPointSize(self.font_size.value())
            elif sender==self.align_combo:
                editor.setAlignment([Qt.AlignmentFlag.AlignLeft,Qt.AlignmentFlag.AlignHCenter,Qt.AlignmentFlag.AlignRight][self.align_combo.currentIndex()])
                return
            editor.mergeCurrentCharFormat(fmt)
        elif self.selected_box():
            b=self.selected_box()
            if b["style"].get("rich_html"):
                requested=dict(self.style_data)
                self.begin_draft(b)
                self.set_style(requested)
                editor=self.draft["editor"]
                editor.selectAll()
                fmt=QTextCharFormat()
                fmt.setFontPointSize(requested["size"])
                fmt.setFontFamilies([self.qt_family()])
                editor.mergeCurrentCharFormat(fmt)
            else:
                self.guard(lambda:self.update_box(b,b["rect"]))
    def pick_text_color(self):
        c=QColorDialog.getColor(QColor.fromRgbF(*self.style_data["color"]),self)
        if c.isValid():
            self.style_data["color"]=[c.redF(),c.greenF(),c.blueF()]
            self.color=tuple(self.style_data["color"])
            self.update_color_button()
            if self.draft is not None:
                fmt=QTextCharFormat()
                fmt.setForeground(c)
                self.draft["editor"].mergeCurrentCharFormat(fmt)
            elif self.selected_box():
                b=self.selected_box()
                if b["style"].get("rich_html"):
                    self.begin_draft(b)
                    self.draft["editor"].selectAll()
                    fmt=QTextCharFormat()
                    fmt.setForeground(c)
                    self.draft["editor"].mergeCurrentCharFormat(fmt)
                else:
                    self.guard(lambda:self.update_box(b,b["rect"]))
    def update_box(self,b,rect):
        style=dict(self.style_data)
        self.mutate(lambda d:put_box(d[self.index],rect,b["text"],style,b["id"]))
        self.selection_page=self.index
        self.selected_id=b["id"]
        self.draw_selection()
    def apply_selection(self,coords):
        mode=self.mode.currentText()
        if mode=="数式を追加":
            self.require()
            p,a,b,r,bounds=self.selection_points(coords)
            if not bounds.contains(a):return
            if r.width<15 or r.height<15:
                r=pdf.Rect(a.x,a.y,min(bounds.x1,a.x+240),min(bounds.y1,a.y+65))
            self.edit_equation({"kind":"box","rect":r,"text":"","style":{**DEFAULT,"size":18,"equation":True,"align":1},"id":None})
            return
        if mode not in ("文章編集","テキストボックス","オブジェクト選択"):
            return super().apply_selection(coords)
        self.require()
        p,a,b,r,bounds=self.selection_points(coords)
        delta=b-a
        distance=(delta.x**2+delta.y**2)**.5
        current=self.selected_box()
        if current and distance>2 and mode!="テキストボックス":
            original=current["rect"]
            scene=self.scene_rect(original)
            x,y=coords[:2]
            if abs(x-scene.right())<=12 and abs(y-scene.bottom())<=12:
                # Resize in displayed coordinates, also handles rotated pages.
                vr=original*p.rotation_matrix
                display_end=b*p.rotation_matrix
                dest=pdf.Rect(vr.x0,vr.y0,max(vr.x0+15,display_end.x),max(vr.y0+15,display_end.y))*p.derotation_matrix
                self.update_box(current,dest)
                return
            if original.contains(a):
                dest=pdf.Rect(original.x0+delta.x,original.y0+delta.y,original.x1+delta.x,original.y1+delta.y)
                self.update_box(current,dest)
                return
        if not bounds.contains(a):return
        if mode=="テキストボックス" and distance>3:
            self.begin_draft({"kind":"box","rect":r,"text":"","style":self.new_text_style(),"id":None})
            return
        found=box_at(p,a)
        if found:
            self.select_box(found)
            return
        self.selected_id=None
        self.clear_overlay()
        if mode=="テキストボックス":
            rr=pdf.Rect(a.x,a.y,min(bounds.x1,a.x+220),min(bounds.y1,a.y+85))
            self.begin_draft({"kind":"box","rect":rr,"text":"","style":self.new_text_style(),"id":None})
        elif mode=="文章編集":
            item=paragraph_at(p,a)
            if item:
                self.begin_draft(item)
            else:
                self.statusBar().showMessage("編集できる文字がありません。画像PDFの場合は先にOCRを実行してください。")
    def double_click(self,pt):
        self.require()
        p,a,_,_,bounds=self.selection_points((pt.x(),pt.y(),pt.x(),pt.y()))
        if not bounds.contains(a):return
        b=box_at(p,a)
        if b:self.begin_draft(b)
        elif self.mode.currentText()=="文章編集":
            item=paragraph_at(p,a)
            if item:self.begin_draft(item)
    def edit_selected(self):
        b=self.selected_box()
        if b:self.begin_draft(b)
        else:self.statusBar().showMessage("編集するテキストボックスを選択してください。")
    def delete_selected(self):
        b=self.selected_box()
        if not b:return
        self.selected_id=None
        self.mutate(lambda d:delete_box(d[self.index],b["id"]))
    def new_text_style(self):
        return {k:v for k,v in self.style_data.items() if k not in ("rich_html","equation","native_math")}
    def edit_equation(self,item):
        dlg=EquationDialog(self,item["text"],item["style"]["size"],item["style"]["color"],item["style"].get("native_math"))
        if dlg.exec()!=dlg.DialogCode.Accepted:return
        style={**item["style"],"size":dlg.size.value(),"equation":True}
        style.pop("rich_html",None)
        style.pop("native_math",None)
        if dlg.native:style["native_math"]=dlg.native
        result=self.session.edit(self.index,lambda d:put_box(d[self.index],item["rect"],dlg.source.toPlainText(),style,item.get("id")))
        self.selected_id=result
        self.selection_page=self.index
        self.dirty=True
        self.matches=[]
        self.set_tool("オブジェクト選択")
        self.refresh()
    def begin_draft(self,item):
        if item["style"].get("equation"):
            self.edit_equation(item)
            return
        if self.draft is not None:return
        self.clear_overlay()
        r=pdf.Rect(item["rect"])
        if r.width<12 or r.height<12:
            raise ValueError("編集範囲が小さすぎます。")
        self.set_style(item["style"])
        self.tabs.setCurrentIndex(1)
        editor=RichEditor()
        f=QFont(self.qt_family())
        f.setPointSizeF(self.style_data["size"])
        f.setBold(self.style_data["bold"])
        f.setItalic(self.style_data["italic"])
        editor.document().setDefaultFont(f)
        editor.setFont(f)
        if item["style"].get("rich_html"):
            editor.setHtml(item["style"]["rich_html"])
        else:
            editor.setTextColor(QColor.fromRgbF(*self.style_data["color"]))
            editor.setPlainText(item["text"])
            editor.selectAll()
            fmt=QTextCharFormat()
            fmt.setFont(f)
            fmt.setForeground(QColor.fromRgbF(*self.style_data["color"]))
            editor.mergeCurrentCharFormat(fmt)
            editor.setAlignment([Qt.AlignmentFlag.AlignLeft,Qt.AlignmentFlag.AlignHCenter,Qt.AlignmentFlag.AlignRight][self.style_data["align"]])
        editor.currentCharFormatChanged.connect(self.sync_character)
        editor.setStyleSheet("QTextEdit { background: rgba(255,255,255,245); border:2px solid #1463d7; padding:3px; selection-background-color:#b7d3ff; color:#162235; }")
        editor.apply_requested.connect(self.commit_draft)
        editor.cancel_requested.connect(self.cancel_draft)
        editor.equation_requested.connect(self.equation_shortcut)
        proxy=self.canvas.scene().addWidget(editor)
        proxy.setZValue(30)
        self.draft={"item":item,"rect":r,"editor":editor,"proxy":proxy}
        self.pages.setEnabled(False)
        self.pages.setDragEnabled(False)
        self.apply_button.show()
        self.cancel_button.show()
        self.help_label.setText("文章を入力。ホームでフォント・文字サイズ・枠の幅と高さを調整できます。")
        self.italic_btn.setToolTip("欧文の斜体。日本語フォントでは未対応。")
        self._setting_style=True
        self.box_width.setEnabled(True)
        self.box_height.setEnabled(True)
        bounds=self.doc[self.index].rect*self.doc[self.index].derotation_matrix
        self.box_width.setMaximum(max(10,int(bounds.x1-r.x0)))
        self.box_height.setMaximum(max(10,int(bounds.y1-r.y0)))
        self.box_width.setValue(max(10,round(r.width)))
        self.box_height.setValue(max(10,round(r.height)))
        self._setting_style=False
        self.position_draft()
        editor.setFocus()
        cursor=editor.textCursor()
        from PySide6.QtGui import QTextCursor
        cursor.movePosition(QTextCursor.MoveOperation.End)
        editor.setTextCursor(cursor)
        editor.document().setModified(False)
    def position_draft(self):
        d=self.draft
        if d is None:return
        r=self.scene_rect(d["rect"])
        d["proxy"].setPos(r.topLeft())
        dpi=d["editor"].logicalDpiX()
        scale=r.width()/max(1,d["rect"].width)*72/max(1,dpi)
        d["proxy"].setScale(scale)
        d["editor"].setFixedSize(max(65,round(r.width()/scale)),max(42,round(r.height()/scale)))
        self.canvas.ensureVisible(d["proxy"],20,20)
    def qt_family(self):
        return {"自動":"Yu Gothic","游ゴシック":"Yu Gothic","メイリオ":"Meiryo","ＭＳ ゴシック":"MS Gothic","Helvetica":"Arial","Times":"Times New Roman","Courier":"Consolas"}.get(self.style_data["family"],"Yu Gothic")
    def preview_font(self):
        # Font sizes are kept in PDF points; proxy scaling handles zoom.
        pass
    def resize_draft(self,*args):
        if self._setting_style or self.draft is None:return
        d=self.draft
        r=d["rect"]
        bounds=self.doc[self.index].rect*self.doc[self.index].derotation_matrix
        d["rect"]=pdf.Rect(r.x0,r.y0,min(bounds.x1,r.x0+self.box_width.value()),min(bounds.y1,r.y0+self.box_height.value()))
        self.position_draft()
        self.preview_font()
    def end_draft(self):
        d=self.draft
        self.draft=None
        if d:
            proxy=d["proxy"]
            self.canvas.scene().removeItem(proxy)
            proxy.deleteLater()
        self.pages.setEnabled(True)
        self.pages.setDragEnabled(True)
        self.apply_button.hide()
        self.cancel_button.hide()
        self.box_width.setEnabled(False)
        self.box_height.setEnabled(False)
        self.tool_changed(self.mode.currentText())
    def cancel_draft(self):
        if self.draft is None:return
        self.end_draft()
        self.render()
    def commit_draft(self):
        if self.draft is None:return
        d=self.draft
        item=d["item"]
        text=d["editor"].toPlainText()
        rect=d["rect"]
        style=dict(self.style_data)
        style.pop("equation",None)
        style["rich_html"]=d["editor"].document().toHtml()
        # Validate + mutate before closing the editor; failures preserve typing.
        try:
            if item["kind"]=="box":
                if not text.strip():
                    raise ValueError("文字を入力してください。")
                result=self.session.edit(self.index,lambda doc:put_box(doc[self.index],rect,text,style,item.get("id")))
                self.selected_id=result
                self.selection_page=self.index
            else:
                if text==item["text"] and not d["editor"].document().isModified() and rect==item["rect"]:
                    self.cancel_draft()
                    return
                def replace(doc):
                    pg=doc[self.index]
                    # Remove the original glyphs; persist the rich replacement as an editable object.
                    replace_paragraph(pg,item,rect,"",{**DEFAULT})
                    return put_box(pg,rect,text,style) if text.strip() else None
                self.selected_id=self.session.edit(self.index,replace)
                self.selection_page=self.index
        except Exception as e:
            QMessageBox.warning(self,"編集内容を確認",str(e))
            return
        self.dirty=True
        self.matches=[]
        self.end_draft()
        if self.selected_id:
            self.set_tool("オブジェクト選択")
        self.refresh()
    def closeEvent(self,e):
        if self.draft is not None:
            QMessageBox.information(self,"編集中","編集中の文章を確定またはキャンセルしてください。")
            e.ignore()
        else:
            super().closeEvent(e)

STYLE="""
QWidget { font-family: "Segoe UI", "Yu Gothic UI", sans-serif; font-size: 12px; color:#1c293b; }
QMainWindow { background:#edf1f6; }
QFrame#quickbar { background:#ffffff; border-bottom:1px solid #dce3ed; }
QLabel#brand { font-size:18px; font-weight:700; color:#183967; padding-right:16px; }
QTabWidget::pane { border:0; background:#ffffff; border-bottom:1px solid #ccd6e4; }
QTabBar::tab { background:#f0f4f9; padding:10px 19px; min-width:45px; color:#35465d; }
QTabBar::tab:selected { background:white; color:#1557ad; font-weight:700; border-bottom:3px solid #2169cd; }
QTabBar::tab:hover { background:#e4efff; }
QScrollArea { background:white; border:0; }
QFrame#ribbonGroup { background:white; border-right:1px solid #dfe5ee; }
QLabel#groupTitle { color:#60718a; font-size:11px; }
QToolButton { background:transparent; border:1px solid transparent; border-radius:5px; padding:5px; color:#20344d; }
QToolButton:hover { background:#e6effd; border-color:#c4daf9; }
QToolButton:checked { background:#d6e7fc; border-color:#6d9edf; }
QComboBox,QSpinBox,QDoubleSpinBox { background:white; border:1px solid #c4cedd; border-radius:4px; padding:3px 5px; min-height:18px; }
QFrame#infobar { background:#f8fafc; border-bottom:1px solid #cfd9e8; }
QLabel#modeLabel { color:#1557ad; font-weight:bold; padding:3px 7px; background:#e5efff; border-radius:4px; }
QPushButton { padding:6px 12px; background:white; border:1px solid #c3cddc; border-radius:5px; }
QPushButton:hover { background:#edf4ff; }
QPushButton#primary { color:white; background:#185abd; border:1px solid #185abd; font-weight:bold; }
QListWidget { background:#f8fafc; border:0; border-right:1px solid #d2dce9; padding:8px; outline:0; }
QListWidget::item { border:1px solid transparent; border-radius:6px; margin:3px; padding:4px; }
QListWidget::item:selected { background:#dceafd; border:1px solid #8db6ec; color:#133b75; }
QStatusBar { background:white; border-top:1px solid #d4deeb; color:#50627a; }
QSplitter::handle { background:#d7e0ec; width:3px; }
"""

def main():
    app=QApplication(sys.argv)
    app.setApplicationName("PDFediting")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window=RibbonEditor()
    if "--self-test" in sys.argv:
        import traceback
        try:
            from rich_math import equation_pdf
            d=pdf.open()
            d.new_page()
            window.load_session(d)
            window.toggle_ribbon()
            assert window.ribbon_hidden
            window.toggle_ribbon()
            equation_pdf(r"\frac{1}{2}")
            window.thumb_timer.stop()
            window.close()
            return 0
        except Exception:
            traceback.print_exc()
            return 1
    window.show()
    if len(sys.argv)>1:
        window.guard(lambda:window.open_path(sys.argv[1]))
    return app.exec()

if __name__=="__main__":
    sys.exit(main())
