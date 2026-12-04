import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import unittest
import pymupdf as pdf
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QTextCursor,QTextCharFormat
from office_widgets import RichEditor
from rich_math import math_source,equation_pdf,rich_pdf
from text_objects import DEFAULT,put_box,box_list

class OfficeWidgetsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
    def test_character_styles(self):
        e=RichEditor()
        e.setPlainText("H2O")
        c=e.textCursor()
        c.setPosition(1)
        c.setPosition(2,QTextCursor.MoveMode.KeepAnchor)
        e.setTextCursor(c)
        e.toggle("sub")
        self.assertEqual(e.currentCharFormat().verticalAlignment(),QTextCharFormat.VerticalAlignment.AlignSubScript)
        html=e.document().toHtml()
        self.assertIn("sub",html)
        with pdf.open(stream=rich_pdf(pdf.Rect(0,0,200,80),html),filetype="pdf") as d:
            self.assertEqual(d.page_count,1)
            self.assertIn("H",d[0].get_text())
    def test_equation_vector_and_reopen(self):
        source=r"\frac{a}{b}+\sqrt{x}"
        with pdf.open(stream=equation_pdf(source),filetype="pdf") as d:
            self.assertEqual(d.page_count,1)
            self.assertEqual(len(d[0].get_images()),0)
        with pdf.open() as doc:
            doc.new_page()
            key=put_box(doc[0],pdf.Rect(40,40,260,110),source,{**DEFAULT,"equation":True,"size":18})
            data=doc.tobytes(garbage=4)
        with pdf.open(stream=data,filetype="pdf") as d:
            item=box_list(d[0])[0]
            self.assertEqual(item["id"],key)
            self.assertEqual(item["text"],source)
            self.assertTrue(item["style"]["equation"])
    def test_ribbon(self):
        from ribbon_app import RibbonEditor
        win=RibbonEditor()
        win.toggle_ribbon()
        self.assertTrue(win.ribbon_hidden)
        win.toggle_ribbon()
        self.assertFalse(win.ribbon_hidden)
        win.close()

if __name__=="__main__":
    unittest.main()
