"""Word-inspired equation editor and character-level rich text."""
from PySide6.QtCore import Qt,Signal,QEvent,QTimer
from PySide6.QtGui import QTextCharFormat,QTextCursor,QFont,QPixmap,QImage,QColor
from PySide6.QtWidgets import (QTextEdit,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPlainTextEdit,
    QPushButton,QComboBox,QDialogButtonBox,QSpinBox,QGridLayout,QGroupBox,QLineEdit,QMessageBox)
import base64
import pymupdf as pdf
from rich_math import SafeDocument,equation_pdf

class RichEditor(QTextEdit):
    apply_requested=Signal()
    cancel_requested=Signal()
    equation_requested=Signal()
    def __init__(self):
        super().__init__()
        self.setDocument(SafeDocument(self))
        self.setAcceptRichText(False)
    def insertFromMimeData(self,source):
        if source.hasText():
            self.insertPlainText(source.text())
    def event(self,e):
        if e.type()==QEvent.Type.ShortcutOverride:
            mods=e.modifiers()
            if mods&Qt.KeyboardModifier.ControlModifier and e.key() in (
                Qt.Key.Key_B,Qt.Key.Key_I,Qt.Key.Key_U,Qt.Key.Key_Equal,Qt.Key.Key_Plus,
                Qt.Key.Key_Z,Qt.Key.Key_Y,Qt.Key.Key_A,Qt.Key.Key_C,Qt.Key.Key_X,Qt.Key.Key_V,
                Qt.Key.Key_L,Qt.Key.Key_E,Qt.Key.Key_R,Qt.Key.Key_J,Qt.Key.Key_Space,
                Qt.Key.Key_Return,Qt.Key.Key_Enter):
                e.accept()
                return True
            if e.key()==Qt.Key.Key_Escape or (mods&Qt.KeyboardModifier.AltModifier and e.key()==Qt.Key.Key_Equal):
                e.accept()
                return True
        return super().event(e)
    def merge_format(self,fmt):
        self.mergeCurrentCharFormat(fmt)
    def toggle(self,kind):
        old=self.currentCharFormat()
        fmt=QTextCharFormat()
        if kind=="bold":
            fmt.setFontWeight(QFont.Weight.Normal if old.fontWeight()>=QFont.Weight.Bold else QFont.Weight.Bold)
        elif kind=="italic":
            fmt.setFontItalic(not old.fontItalic())
        elif kind=="underline":
            fmt.setFontUnderline(not old.fontUnderline())
        elif kind in ("sub","super"):
            target=QTextCharFormat.VerticalAlignment.AlignSubScript if kind=="sub" else QTextCharFormat.VerticalAlignment.AlignSuperScript
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignNormal if old.verticalAlignment()==target else target)
        elif kind=="clear":
            fmt.setFontWeight(QFont.Weight.Normal)
            fmt.setFontItalic(False)
            fmt.setFontUnderline(False)
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignNormal)
        self.merge_format(fmt)
    def keyPressEvent(self,e):
        k=e.key()
        mods=e.modifiers()
        ctrl=bool(mods&Qt.KeyboardModifier.ControlModifier)
        shift=bool(mods&Qt.KeyboardModifier.ShiftModifier)
        if k==Qt.Key.Key_Escape:
            self.cancel_requested.emit()
        elif mods&Qt.KeyboardModifier.AltModifier and k==Qt.Key.Key_Equal:
            self.equation_requested.emit()
        elif ctrl and k in (Qt.Key.Key_Return,Qt.Key.Key_Enter):
            self.apply_requested.emit()
        elif ctrl and k in (Qt.Key.Key_B,Qt.Key.Key_I,Qt.Key.Key_U):
            self.toggle({Qt.Key.Key_B:"bold",Qt.Key.Key_I:"italic",Qt.Key.Key_U:"underline"}[k])
        elif ctrl and k in (Qt.Key.Key_Equal,Qt.Key.Key_Plus):
            self.toggle("super" if shift or k==Qt.Key.Key_Plus else "sub")
        elif ctrl and k in (Qt.Key.Key_L,Qt.Key.Key_E,Qt.Key.Key_R,Qt.Key.Key_J):
            self.setAlignment({Qt.Key.Key_L:Qt.AlignmentFlag.AlignLeft,Qt.Key.Key_E:Qt.AlignmentFlag.AlignHCenter,Qt.Key.Key_R:Qt.AlignmentFlag.AlignRight,Qt.Key.Key_J:Qt.AlignmentFlag.AlignJustify}[k])
        elif ctrl and k==Qt.Key.Key_Space:
            self.toggle("clear")
        else:
            super().keyPressEvent(e)

TEMPLATES={
    "分数":(r"\frac{#1}{#2}",["分子","分母"]),
    "上付き":(r"{#1}^{#2}",["基底","指数"]),
    "下付き":(r"{#1}_{#2}",["基底","添字"]),
    "上下付き":(r"{#1}_{#2}^{#3}",["基底","下付き","上付き"]),
    "平方根":(r"\sqrt{#1}",["根号の中"]),
    "n乗根":(r"\sqrt[#1]{#2}",["次数","根号の中"]),
    "積分":(r"\int_{#1}^{#2} #3",["下限","上限","被積分関数"]),
    "総和":(r"\sum_{#1}^{#2} #3",["下限","上限","式"]),
    "積":(r"\prod_{#1}^{#2} #3",["下限","上限","式"]),
    "極限":(r"\lim_{#1\to #2} #3",["変数","極限値","式"]),
    "括弧":(r"\left(#1\right)",["式"]),
    "ベクトル":(r"\vec{#1}",["変数"]),
    "上線":(r"\overline{#1}",["式"]),
    "分数微分":(r"\frac{d #1}{d #2}",["関数","変数"]),
}
SYMBOLS=["α","β","γ","θ","ω","π","μ","λ","∑","∫","∞","×","÷","≤","≥","≠",r"\Delta",r"\partial",r"\nabla",r"\rightarrow",r"\pm",r"\cdot"]

class EquationDialog(QDialog):
    def __init__(self,parent,source="",size=18,color=(0,0,0),native=None):
        super().__init__(parent)
        self.setWindowTitle("数式エディター — 構造・記号")
        self.resize(760,460)
        self.color=color
        self.native=native
        layout=QVBoxLayout(self)
        native_button=QPushButton("Microsoft Word の純正数式エディターを使用（Wordが必要）")
        native_button.clicked.connect(self.open_native)
        layout.addWidget(native_button)
        reset=QPushButton("独自エディターに切り替える")
        reset.clicked.connect(self.reset_native)
        layout.addWidget(reset)
        tools=QGroupBox("数式の構造")
        grid=QGridLayout(tools)
        for i,name in enumerate(TEMPLATES):
            button=QPushButton(name)
            button.clicked.connect(lambda checked=False,n=name:self.structure(n))
            grid.addWidget(button,i//7,i%7)
        layout.addWidget(tools)
        symbols=QGroupBox("記号")
        sg=QGridLayout(symbols)
        for i,s in enumerate(SYMBOLS):
            b=QPushButton(s)
            b.clicked.connect(lambda checked=False,t=s:self.source.insertPlainText(t+" "))
            sg.addWidget(b,i//11,i%11)
        layout.addWidget(symbols)
        self.source=QPlainTextEdit(source)
        self.source.setPlaceholderText(r"例: \frac{a}{b}+\sqrt{x}  または  (a)/(b)")
        self.source.setMaximumHeight(90)
        layout.addWidget(QLabel("入力（LaTeX／簡易UnicodeMath）"))
        layout.addWidget(self.source)
        row=QHBoxLayout()
        row.addWidget(QLabel("文字サイズ"))
        self.size=QSpinBox()
        self.size.setRange(6,144)
        self.size.setValue(int(size))
        self.size.setSuffix(" pt")
        row.addWidget(self.size)
        row.addStretch()
        layout.addLayout(row)
        self.preview=QLabel("数式プレビュー")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(85)
        self.preview.setStyleSheet("background:white; border:1px solid #cbd5e1;")
        layout.addWidget(self.preview,1)
        self.status=QLabel("")
        layout.addWidget(self.status)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.ok=buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("挿入・確定")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render_preview)
        self.source.textChanged.connect(lambda:self.timer.start(250))
        self.size.valueChanged.connect(lambda:self.timer.start(150))
        self.source.setReadOnly(bool(self.native))
        self.render_preview()
    def open_native(self):
        from native_word import native_edit
        try:
            result=native_edit(self,self.native)
            if result:
                self.native=result
                self.source.setPlainText("Microsoft Word 数式 (OMML)")
                self.source.setReadOnly(True)
                self.render_preview()
        except Exception as e:
            QMessageBox.warning(self,"Word数式",str(e))
    def reset_native(self):
        if self.native:
            self.native=None
            self.source.setReadOnly(False)
            self.source.clear()
            self.render_preview()
    def structure(self,name):
        if self.native:return
        template,labels=TEMPLATES[name]
        d=QDialog(self)
        d.setWindowTitle(name)
        layout=QVBoxLayout(d)
        fields=[]
        for label in labels:
            layout.addWidget(QLabel(label))
            f=QLineEdit()
            fields.append(f)
            layout.addWidget(f)
        selected=self.source.textCursor().selectedText()
        if selected:
            fields[0].setText(selected)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        layout.addWidget(buttons)
        if d.exec()==QDialog.DialogCode.Accepted:
            for i,f in enumerate(fields,1):
                template=template.replace("#"+str(i),f.text() or "x")
            self.source.insertPlainText(template)
            self.source.setFocus()
    def render_preview(self):
        try:
            data=base64.b64decode(self.native["pdf"],validate=True) if self.native else equation_pdf(self.source.toPlainText(),self.size.value(),self.color)
            with pdf.open(stream=data,filetype="pdf") as doc:
                p=doc[0]
                factor=min(3,640/max(p.rect.width,1),100/max(p.rect.height,1))
                pix=p.get_pixmap(matrix=pdf.Matrix(factor,factor),alpha=False)
                image=QImage(pix.samples,pix.width,pix.height,pix.stride,QImage.Format.Format_RGB888).copy()
                self.preview.setPixmap(QPixmap.fromImage(image))
            self.status.setText("構文 OK")
            self.ok.setEnabled(True)
        except Exception as e:
            self.preview.clear()
            self.preview.setText("数式を入力してください")
            self.status.setText(str(e).splitlines()[-1][:150])
            self.ok.setEnabled(False)
    def accept(self):
        self.render_preview()
        if self.ok.isEnabled():
            super().accept()
