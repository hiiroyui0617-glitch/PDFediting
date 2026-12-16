"""PDFediting 2.0: independent PDF workspace for Windows."""
import sys
import os
import tempfile
from pathlib import Path

# PyInstaller windowed executables have no console streams. Some PDF and
# matplotlib backends still write diagnostics, so supply real streams.
if sys.stdout is None or sys.stderr is None:
    log_path=os.environ.get("PDFEDITING_LOG") or str(Path(tempfile.gettempdir())/"PDFediting.log")
    log=open(log_path,"a",encoding="utf-8",buffering=1)
    if sys.stdout is None:
        sys.stdout=log
    if sys.stderr is None:
        sys.stderr=log
if "--self-test" in sys.argv:
    import faulthandler
    faulthandler.enable()


import pymupdf as pdf
from PySide6.QtCore import Qt, QRectF, QSignalBlocker
from PySide6.QtGui import QAction, QKeySequence, QImage, QPainter, QColor
from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog
from PySide6.QtWidgets import (
    QApplication, QWidget, QFrame, QLabel, QPushButton, QToolButton,
    QVBoxLayout, QHBoxLayout, QScrollArea, QStackedWidget, QButtonGroup,
    QSpinBox, QDialog, QMessageBox
)
from ribbon_app import RibbonEditor, STYLE
from pdf_engine import save_atomic

# Each item is a real command from the existing editor, or a canvas tool.
TOOLS = (
    ("すべてのツール", (
        ("閲覧・選択", "閲覧", "tool"),
        ("PDFを編集", "文章編集", "tool"),
        ("テキストを追加", "テキストボックス", "tool"),
        ("画像を追加", "画像を追加", "tool"),
        ("PDFを結合", "PDFを挿入・結合", "action"),
        ("ページを整理", "ページ整理", "category"),
        ("PDFを書き出す", "変換", "category"),
        ("スキャンとOCR", "スキャン", "category"),
        ("PDFを保護", "保護", "category"),
    )),
    ("編集", (
        ("文章を直接編集", "文章編集", "tool"),
        ("オブジェクトを選択・移動", "オブジェクト選択", "tool"),
        ("テキストボックス", "テキストボックス", "tool"),
        ("画像を追加", "画像を追加", "tool"),
        ("元の画像を移動", "画像を移動", "tool"),
        ("元の画像を拡大・縮小", "画像サイズ変更", "tool"),
        ("元の画像を置換", "画像を置換", "tool"),
        ("文字の書式を変更", "文字サイズ・書式変更", "tool"),
        ("全ページの文字検索・置換", "全ページの文字検索・置換", "action"),
        ("数式を追加", "数式を追加", "tool"),
        ("ヘッダー・フッター・ページ番号", "ヘッダー・フッター・ページ番号", "action"),
        ("四角形", "四角形", "tool"),
        ("線", "線", "tool"),
        ("書式パネル", "ホーム", "ribbon"),
    )),
    ("注釈・フォーム", (
        ("ハイライト", "ハイライト", "tool"),
        ("下線", "下線", "tool"),
        ("取り消し線", "取り消し線", "tool"),
        ("コメント", "コメント", "tool"),
        ("フォームに入力", "フォーム入力", "tool"),
        ("署名画像を配置（電子署名ではない）", "画像を追加", "tool"),
        ("現在のページの注釈を削除", "注釈を削除（現在のページ）", "action"),
    )),
    ("ページ整理", (
        ("PDFを挿入・結合", "PDFを挿入・結合", "action"),
        ("画像からページを追加", "画像をページとして追加", "action"),
        ("空白ページ", "空白ページ追加", "action"),
        ("ページを複製", "複製", "action"),
        ("ページを削除", "削除", "action"),
        ("左90°回転", "左90°回転", "action"),
        ("右90°回転", "右90°回転", "action"),
        ("上へ移動", "上へ移動", "action"),
        ("下へ移動", "下へ移動", "action"),
        ("ページを抽出", "ページ抽出", "action"),
        ("ページを分割", "ページごとに分割", "action"),
        ("トリミング", "トリミング", "tool"),
    )),
    ("変換", (
        ("Office → PDF", "Office → PDF", "action"),
        ("PDF → Word", "PDF → Word", "action"),
        ("PDF → Excel（表抽出）", "PDF → Excel（表抽出）", "action"),
        ("PDF → PowerPoint（画像）", "PDF → PowerPoint（画像スライド）", "action"),
        ("PNG画像として出力", "PNG画像として出力", "action"),
        ("テキストとして出力", "テキストとして出力", "action"),
        ("PDFを軽量化（可逆圧縮）", "PDF軽量化（可逆圧縮）", "action"),
    )),
    ("スキャン", (
        ("スキャン補正・高解像度OCR", "スキャン補正・高解像度OCR", "action"),
        ("検索可能PDFを作成", "検索可能PDF（OCR・別ファイル）", "action"),
    )),
    ("保護", (
        ("パスワード付き保存", "パスワード付き保存", "action"),
        ("墨消し（元の内容を削除）", "墨消し（内容削除）", "tool"),
        ("白塗り（内容は残る）", "白塗り（重ね描き）", "tool"),
        ("文書情報", "文書情報", "action"),
    )),
)

WORKSPACE_STYLE = """
QMainWindow { background:#ededed; }
QLabel#brand { color:#242424; font-size:19px; }
QFrame#quickbar { background:#ffffff; border-bottom:1px solid #d8d8d8; }
QFrame#toolRail { background:#fafafa; border-right:1px solid #d7d7d7; }
QLabel#toolHeading { color:#242424; font-size:16px; font-weight:700; padding:7px; }
QPushButton#category { text-align:left; padding:8px 10px; border:1px solid transparent; background:transparent; }
QPushButton#category:checked { background:#e4eaf4; color:#174d99; font-weight:bold; }
QPushButton#category:hover { background:#ececec; }
QPushButton#command { text-align:left; padding:9px 10px; border:1px solid #e4e4e4; background:white; }
QPushButton#command:hover { background:#edf3fc; border-color:#b5cbe9; }
QPushButton#command:checked { background:#e2edfc; border-color:#8bb1e8; }
QFrame#pageRail { background:#fafafa; border-left:1px solid #d7d7d7; }
QFrame#navigator { background:#fff; border-top:1px solid #d7d7d7; }
QLabel#docLabel { font-size:13px; font-weight:600; color:#303030; }
QListWidget { background:#f7f7f7; border:0; padding:6px; }
QListWidget::item:selected { background:#e1ebfb; border:1px solid #97b7e5; }
"""

class WorkspaceEditor(RibbonEditor):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(900, 590)
        self.setWindowTitle("PDFediting 2.0")
        self._build_workspace()
        self.set_tool("閲覧")

    def _build_workspace(self):
        shell = self.centralWidget()
        outer = shell.layout()
        split = self.pages.parentWidget()
        # Preserve the existing splitter and its canvas reference.
        outer.removeWidget(split)
        work = QWidget(shell)
        h = QHBoxLayout(work)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("toolRail")
        rail.setFixedWidth(246)
        left = QVBoxLayout(rail)
        left.setContentsMargins(10, 8, 10, 8)
        left.setSpacing(4)
        heading = QLabel("ツール")
        heading.setObjectName("toolHeading")
        left.addWidget(heading)
        self.category_buttons = QButtonGroup(self)
        self.category_buttons.setExclusive(True)
        self.category_index = {}
        self.tool_stack = QStackedWidget()
        for i, (category, items) in enumerate(TOOLS):
            cat = QPushButton(category)
            cat.setObjectName("category")
            cat.setCheckable(True)
            self.category_buttons.addButton(cat, i)
            self.category_index[category] = i
            left.addWidget(cat)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            inner = QWidget()
            col = QVBoxLayout(inner)
            col.setContentsMargins(0, 6, 0, 0)
            col.setSpacing(5)
            for label, target, kind in items:
                b = QPushButton(label)
                b.setObjectName("command")
                if kind == "tool":
                    assert self.mode.findText(target) >= 0, target
                    b.setCheckable(True)
                    self.tool_buttons.append((target, b))
                    b.clicked.connect(lambda _=False, n=target: self.choose_tool(n))
                elif kind == "action":
                    assert target in self.legacy_actions, target
                    b.clicked.connect(lambda _=False, n=target: self.legacy_actions[n].trigger())
                elif kind == "category":
                    b.clicked.connect(lambda _=False, n=target: self.show_category(n))
                elif kind == "ribbon":
                    b.clicked.connect(lambda _=False: self.show_format())
                col.addWidget(b)
            col.addStretch()
            scroll.setWidget(inner)
            self.tool_stack.addWidget(scroll)
        self.category_buttons.idClicked.connect(self.tool_stack.setCurrentIndex)
        self.category_buttons.button(0).setChecked(True)
        left.addWidget(self.tool_stack, 1)
        left.addWidget(QLabel("ローカル処理 • アカウント不要"))
        self.tool_rail = rail
        h.addWidget(rail)
        # Move thumbnails to the right, still inside the original splitter.
        split.insertWidget(0, self.canvas)
        self.pages.setMaximumWidth(240)
        self.pages.setMinimumWidth(100)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([1000, 172])
        h.addWidget(split, 1)
        outer.addWidget(work, 1)

        top = shell.findChild(QFrame, "quickbar")
        quick = top.layout()
        self.doc_label = QLabel("PDFを開く")
        self.doc_label.setObjectName("docLabel")
        quick.insertWidget(1, self.doc_label, 1)
        self._quick(quick, "新規", self.new_pdf)
        self._quick(quick, "検索", self.search)
        self._quick(quick, "印刷", self.print_document)
        self._quick(quick, "ツール", None, toggle=rail)
        self._quick(quick, "ページ一覧", None, toggle=self.pages)
        # The existing save action opens Save As. Ctrl+S now does a real
        # atomic overwrite of the current file; Save As is still available.
        old_save = self.legacy_actions["保存"]
        old_save.setShortcut(QKeySequence())
        save = QAction("上書き保存", self)
        save.setShortcut(QKeySequence("Ctrl+S"))
        save.setIcon(old_save.icon())
        save.triggered.connect(lambda: self.guard(self.save_current))
        self.addAction(save)
        for b in top.findChildren(QToolButton):
            if b.defaultAction() == old_save:
                b.setDefaultAction(save)
        self._quick(quick, "別名保存", self.save)
        # Preserve old ribbon as contextual formatting, rather than removing it.
        if not self.ribbon_hidden:
            self.toggle_ribbon()
        self.ribbon_toggle.setText("書式・詳細ツール")
        self.canvas.setBackgroundBrush(QColor("#dddddd"))

        nav = QFrame()
        nav.setObjectName("navigator")
        bar = QHBoxLayout(nav)
        bar.setContentsMargins(10, 5, 10, 5)
        self._quick(bar, "先頭", lambda: self.goto(0))
        self._quick(bar, "‹", lambda: self.goto(self.index - 1))
        self.page_number = QSpinBox()
        self.page_number.setRange(1, 1)
        self.page_number.setKeyboardTracking(False)
        self.page_number.setEnabled(False)
        self.page_number.valueChanged.connect(self.jump_from_spin)
        bar.addWidget(self.page_number)
        self.page_total = QLabel("/ 0")
        bar.addWidget(self.page_total)
        self._quick(bar, "›", lambda: self.goto(self.index + 1))
        self._quick(bar, "末尾", lambda: self.goto(self.doc.page_count - 1) if self.session else None)
        bar.addStretch()
        self._quick(bar, "−", lambda: self.zoom(1 / 1.2))
        self.zoom_value = QLabel("150%")
        bar.addWidget(self.zoom_value)
        self._quick(bar, "＋", lambda: self.zoom(1.2))
        self._quick(bar, "幅に合わせる", self.fit_width)
        self._quick(bar, "全体に合わせる", self.fit_page)
        self._quick(bar, "連続閲覧", self.continuous)
        outer.addWidget(nav)
        print_action = QAction("印刷", self)
        print_action.setShortcut(QKeySequence("Ctrl+P"))
        print_action.triggered.connect(lambda: self.guard(self.print_document))
        self.addAction(print_action)

    def _quick(self, layout, label, fn, toggle=None):
        b = QPushButton(label)
        if toggle is None:
            b.clicked.connect(lambda _=False: self.guard(fn))
        else:
            b.setCheckable(True)
            b.setChecked(True)
            b.toggled.connect(lambda checked: toggle.setVisible(checked))
        layout.addWidget(b)
        return b

    def show_category(self, name):
        i = self.category_index[name]
        self.category_buttons.button(i).setChecked(True)
        self.tool_stack.setCurrentIndex(i)

    def show_format(self):
        self.tabs.setCurrentIndex(1)
        if self.ribbon_hidden:
            self.toggle_ribbon()

    def choose_tool(self, name):
        if self.draft is not None:
            self.tool_changed(self.mode.currentText())
            self.statusBar().showMessage("編集中の文章を確定またはキャンセルしてください。")
            return
        self.set_tool(name)
        if name in ("文章編集", "テキストボックス", "文字サイズ・書式変更"):
            self.show_format()

    def begin_draft(self, item):
        self.show_format()
        super().begin_draft(item)

    def load_session(self, doc, path=None, password=None):
        super().load_session(doc, path, password)
        self.set_tool("閲覧")

    def title(self):
        name = Path(self.path).name if self.path else "新規PDF"
        title = ("＊" if self.dirty else "") + name
        self.setWindowTitle(title + " — PDFediting 2.0")
        if hasattr(self, "doc_label"):
            self.doc_label.setText(title)
            self.doc_label.setToolTip(str(self.path or name))

    def render(self, marks=None):
        super().render(marks)
        if hasattr(self, "page_number") and self.session:
            with QSignalBlocker(self.page_number):
                self.page_number.setEnabled(True)
                self.page_number.setRange(1, self.doc.page_count)
                self.page_number.setValue(self.index + 1)
            self.page_total.setText("/ " + str(self.doc.page_count))
            self.zoom_value.setText(f"{self.scale * 100:.0f}%")

    def jump_from_spin(self, n):
        self.goto(n - 1)
        if self.session:
            with QSignalBlocker(self.page_number):
                self.page_number.setValue(self.index + 1)

    def fit_page(self):
        self.require()
        p = self.doc[self.index].rect
        v = self.canvas.viewport()
        self.scale = max(.05, min(5, (v.width()-24)/p.width, (v.height()-24)/p.height))
        self.render()

    def save_current(self):
        self.require()
        if not self.path:
            self.save()
            return
        if not self.dirty:
            self.statusBar().showMessage("保存済みです。", 3000)
            return
        save_atomic(self.doc, self.path, self.password)
        self.dirty = False
        self.title()
        self.statusBar().showMessage("保存しました：" + str(self.path), 5000)

    def print_document(self):
        self.require()
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dialog = QPrintDialog(printer, self)
        dialog.setMinMax(1, self.doc.page_count)
        dialog.setFromTo(1, self.doc.page_count)
        dialog.setOption(QAbstractPrintDialog.PrintDialogOption.PrintPageRange, True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        first = max(1, printer.fromPage() or 1)
        last = min(self.doc.page_count, printer.toPage() or self.doc.page_count)
        numbers = list(range(first - 1, last))
        if printer.pageOrder() == QPrinter.PageOrder.LastPageFirst:
            numbers.reverse()
        painter = QPainter()
        if not painter.begin(printer):
            raise RuntimeError("プリンターを開始できませんでした。")
        try:
            for i, n in enumerate(numbers):
                if i and not printer.newPage():
                    raise RuntimeError("印刷ページを追加できませんでした。")
                page = self.doc[n]
                # Print the PDF appearance at up to 300 dpi. Original file
                # remains untouched; this is raster printing, not conversion.
                scale = min(300 / 72, 5000 / max(page.rect.width, page.rect.height))
                pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False, annots=True)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
                viewport = painter.viewport()
                ratio = min(viewport.width()/img.width(), viewport.height()/img.height())
                w, h = img.width()*ratio, img.height()*ratio
                target = QRectF(viewport.x()+(viewport.width()-w)/2, viewport.y()+(viewport.height()-h)/2, w, h)
                painter.drawImage(target, img)
        finally:
            painter.end()
        self.statusBar().showMessage("印刷データを送信しました。", 4000)

def self_test(window):
    import tempfile
    from rich_math import equation_pdf
    with tempfile.TemporaryDirectory() as td:
        p = str(Path(td) / "test.pdf")
        d = pdf.open()
        d.new_page().insert_text((72, 72), "PDFediting")
        d.new_page()
        d.save(p)
        d.close()
        window.open_path(p)
        assert window.doc.page_count == 2
        assert window.mode.currentText() == "閲覧"
        window.show_category("ページ整理")
        window.page_number.setValue(2)
        assert window.index == 1
        window.choose_tool("文章編集")
        assert not window.ribbon_hidden
        window.set_tool("閲覧")
        window.rotate(90)
        window.save_current()
        with pdf.open(p) as saved:
            assert saved[1].rotation == 90
        window.undo()
        assert window.doc[1].rotation == 0
        window.redo()
        assert window.doc[1].rotation == 90
        window.save_current()
        equation_pdf(r"\frac{1}{2}")
        window.thumb_timer.stop()
        window.close()
        window.session.doc.close()

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("PDFediting")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE + WORKSPACE_STYLE)
    if "--classic" in sys.argv and "--self-test" not in sys.argv:
        window = RibbonEditor()
    else:
        window = WorkspaceEditor()
    if "--self-test" in sys.argv:
        import traceback
        try:
            self_test(window)
            print("PDFediting self-test passed", flush=True)
            return 0
        except Exception:
            traceback.print_exc()
            return 1
    window.show()
    paths = [a for a in sys.argv[1:] if not a.startswith("--")]
    if paths:
        window.guard(lambda: window.open_path(paths[0]))
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
