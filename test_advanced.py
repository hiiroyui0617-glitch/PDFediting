import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import tempfile
import unittest
from pathlib import Path
import pymupdf as pdf
from advanced_engine import spans_at,edit_span,add_text,stamp_pages,equation_png,image_at,edit_image
from conversion import make_scan,export_word,export_excel,export_powerpoint

class AdvancedTests(unittest.TestCase):
    def setUp(self):
        self.doc=pdf.open()
        self.doc.new_page(width=400,height=600)
        self.doc[0].insert_text((60,80),"Original",fontsize=12)
    def tearDown(self):
        self.doc.close()
    def test_move_and_resize_text(self):
        p=self.doc[0]
        span=spans_at(p,pdf.Point(70,76))[0]
        edit_span(p,span,"Edited",origin=(90,110),size=16)
        self.assertNotIn("Original",p.get_text())
        self.assertIn("Edited",p.get_text())
        self.assertAlmostEqual(p.search_for("Edited")[0].x0,90,places=0)
    def test_japanese_and_stamp(self):
        add_text(self.doc[0],pdf.Rect(20,130,380,200),"日本語",12,(0,0,0))
        stamp_pages(self.doc,[0],"Page {page}/{total}","下中央",12,(0,0,0))
        text=self.doc[0].get_text()
        self.assertIn("日本語",text)
        self.assertIn("Page 1/1",text)
    def test_equation_image(self):
        png=equation_png(r"\frac{1}{2}",18,(0,0,0))
        self.assertTrue(png.startswith(b"\x89PNG"))
        p=self.doc[0]
        p.insert_image(pdf.Rect(20,200,90,260),stream=png)
        item=image_at(p,pdf.Point(55,230))
        edit_image(p,item,pdf.Rect(120,200,190,260))
        self.assertTrue(any(i["bbox"][0]>=110 for i in p.get_image_info(xrefs=True)))
    def test_scan_and_office(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            make_scan(self.doc,[0],folder/"scan.pdf","白黒",150,True)
            with pdf.open(folder/"scan.pdf") as out:
                self.assertEqual(out.page_count,1)
                self.assertGreater(len(out[0].get_images()),0)
            export_word(self.doc,folder/"out.docx","テキスト優先")
            export_excel(self.doc,folder/"out.xlsx")
            export_powerpoint(self.doc,folder/"out.pptx")
            for ext in ["docx","xlsx","pptx"]:
                self.assertGreater((folder/("out."+ext)).stat().st_size,0)
    def test_gui_smoke(self):
        from PySide6.QtWidgets import QApplication
        from advanced_app import AdvancedEditor,ContinuousDialog
        app=QApplication.instance() or QApplication([])
        editor=AdvancedEditor()
        d=pdf.open()
        d.new_page()
        d.new_page()
        editor.load_session(d)
        editor.next_thumb()
        self.assertEqual(editor.pages.count(),2)
        editor.rotate(90)
        self.assertEqual(editor.doc[0].rotation,90)
        editor.undo()
        self.assertEqual(editor.doc[0].rotation,0)
        dialog=ContinuousDialog(editor)
        self.assertEqual(len(dialog.labels),2)
        dialog.close()
        editor.thumb_timer.stop()
        editor.dirty=False
        editor.close()
        app.processEvents()

if __name__=="__main__":
    unittest.main()
