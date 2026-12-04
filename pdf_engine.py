# PDFediting - local PDF engine
import os
import tempfile
from pathlib import Path
import pymupdf as pdf

def open_pdf(path, password=None):
    doc = pdf.open(path)
    if not doc.is_pdf:
        doc.close()
        raise ValueError("PDFファイルを選択してください。")
    if doc.needs_pass and not doc.authenticate(password or ""):
        doc.close()
        raise PermissionError("PDFのパスワードが必要、または誤っています。")
    if not doc.page_count:
        doc.close()
        raise ValueError("ページがありません。")
    return doc

def font_name(text):
    return "helv" if text.isascii() else "japan"

def parse_pages(value, count):
    result = []
    for token in value.split(","):
        token = token.strip()
        if "-" in token:
            a, b = map(int, token.split("-", 1))
            if not 1 <= a <= b <= count:
                raise ValueError("ページ範囲が不正です。")
            result.extend(range(a-1,b))
        else:
            n = int(token)
            if not 1 <= n <= count:
                raise ValueError("ページ番号が不正です。")
            result.append(n-1)
    return list(dict.fromkeys(result))

def save_atomic(doc, path, password=None):
    path = Path(path).absolute()
    fd, tmp = tempfile.mkstemp(suffix=".pdf", dir=path.parent)
    os.close(fd)
    try:
        options = dict(garbage=4, deflate=True, encryption=pdf.PDF_ENCRYPT_NONE)
        if password:
            options.update(encryption=pdf.PDF_ENCRYPT_AES_256,
                           owner_pw=password, user_pw=password)
        doc.save(tmp, **options)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)

def replace_span(page, span, text):
    if "\n" in text:
        raise ValueError("既存文字の置換は1行ずつ行ってください。")
    rect = pdf.Rect(span["bbox"])
    size = span["size"]
    font = font_name(text)
    if text:
        width = pdf.Font(font).text_length(text, fontsize=size)
        if span["origin"][0] + width > (page.rect * page.derotation_matrix).x1:
            raise ValueError("新しい文字列がページの右端を超えます。")
    color = tuple(((span["color"] >> shift) & 255)/255 for shift in (16,8,0))
    # Remove text only, retaining underlying pictures and line art.
    page.add_redact_annot(rect, fill=False, cross_out=False)
    page.apply_redactions(images=0, graphics=0, text=0)
    if text:
        page.insert_text(pdf.Point(span["origin"]), text, fontsize=size,
                         fontname=font, color=color)

class Session:
    def __init__(self, doc):
        self.doc = doc
        self.undo_stack = []
        self.redo_stack = []
        self.limit = 15

    def snapshot(self, index):
        return self.doc.tobytes(encryption=pdf.PDF_ENCRYPT_NONE), index

    def restore(self, state):
        data, index = state
        new = pdf.open(stream=data, filetype="pdf")
        self.doc.close()
        self.doc = new
        return min(index, new.page_count-1)

    def edit(self, index, operation):
        before = self.snapshot(index)
        try:
            result = operation(self.doc)
        except Exception:
            self.restore(before)
            raise
        self.undo_stack.append(before)
        self.undo_stack = self.undo_stack[-self.limit:]
        self.redo_stack.clear()
        return result

    def undo(self, index):
        if not self.undo_stack:
            return index
        self.redo_stack.append(self.snapshot(index))
        return self.restore(self.undo_stack.pop())

    def redo(self, index):
        if not self.redo_stack:
            return index
        self.undo_stack.append(self.snapshot(index))
        return self.restore(self.redo_stack.pop())
