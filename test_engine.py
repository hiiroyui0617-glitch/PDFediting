import tempfile
import unittest
from pathlib import Path
import pymupdf as pdf
from pdf_engine import Session, parse_pages, replace_span, save_atomic, open_pdf

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.doc=pdf.open()
        self.doc.new_page()
        self.doc[0].insert_text((60,60),"Original",fontsize=12)

    def tearDown(self):
        if not self.doc.is_closed:
            self.doc.close()

    def test_ranges(self):
        self.assertEqual(parse_pages("1,3-5,3",5),[0,2,3,4])
        with self.assertRaises(ValueError):
            parse_pages("0",5)

    def test_replace(self):
        p=self.doc[0]
        span=p.get_text("dict")["blocks"][0]["lines"][0]["spans"][0]
        replace_span(p,span,"Edited")
        self.assertNotIn("Original",p.get_text())
        self.assertIn("Edited",p.get_text())

    def test_japanese(self):
        p=self.doc[0]
        p.insert_text((60,100),"日本語の編集",fontname="japan",fontsize=12)
        self.assertIn("日本語",p.get_text())

    def test_history_and_rollback(self):
        session=Session(self.doc)
        session.edit(0,lambda d:d.new_page())
        self.assertEqual(session.doc.page_count,2)
        session.undo(0)
        self.assertEqual(session.doc.page_count,1)
        session.redo(0)
        self.assertEqual(session.doc.page_count,2)
        def fail(d):
            d.new_page()
            raise ValueError("rollback")
        with self.assertRaises(ValueError):
            session.edit(0,fail)
        self.assertEqual(session.doc.page_count,2)
        session.doc.close()

    def test_save_and_encryption(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"protected.pdf"
            save_atomic(self.doc,path,"test123")
            with self.assertRaises(PermissionError):
                open_pdf(path)
            with open_pdf(path,"test123") as d:
                self.assertIn("Original",d[0].get_text())

    def test_redaction(self):
        p=self.doc[0]
        p.add_redact_annot(p.search_for("Original")[0],fill=(0,0,0))
        p.apply_redactions(images=2,graphics=2,text=0)
        self.assertNotIn("Original",p.get_text())

if __name__=="__main__":
    unittest.main()
