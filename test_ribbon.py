"""Regression tests for v1.0 text editing and ribbon UI."""
import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import unittest
import pymupdf as pdf
from pdf_engine import Session
from text_objects import DEFAULT,box_list,box_at,put_box,delete_box,paragraph_at,replace_paragraph

class TextObjectTests(unittest.TestCase):
    def make_doc(self,rotation=0):
        d=pdf.open()
        p=d.new_page(width=400,height=600)
        p.insert_text((40,70),"Original paragraph",fontsize=12)
        p.insert_text((40,85),"Second line",fontsize=12)
        p.insert_text((40,180),"Keep this",fontsize=12)
        p.draw_rect(pdf.Rect(32,40,260,115),color=(0,0,1))
        p.set_rotation(rotation)
        return d
    def test_paragraph_and_box_roundtrip(self):
        for rotation in (0,90,180,270):
            with self.subTest(rotation=rotation):
                d=self.make_doc(rotation)
                bid=put_box(d[0],pdf.Rect(40,240,290,330),"日本語のテキスト\nABC",DEFAULT)
                data=d.tobytes(garbage=4,deflate=True)
                d.close()
                d=pdf.open(stream=data,filetype="pdf")
                p=d[0]
                self.assertEqual(box_at(p,pdf.Point(60,260))["id"],bid)
                self.assertIn("日本語のテキスト",p.get_text())
                put_box(p,pdf.Rect(70,250,330,350),"再編集済み",DEFAULT,bid)
                p=d.reload_page(p)
                self.assertEqual(len(box_list(p)),1)
                self.assertIn("再編集済み",p.get_text())
                self.assertNotIn("日本語のテキスト",p.get_text())
                item=paragraph_at(p,pdf.Point(50,70))
                replace_paragraph(p,item,item["rect"],"Edited paragraph\nNew line",item["style"])
                p=d.reload_page(p)
                text=p.get_text()
                self.assertIn("Edited paragraph",text)
                self.assertIn("New line",text)
                self.assertIn("Keep this",text)
                self.assertIn("再編集済み",text)
                self.assertNotIn("Original paragraph",text)
                self.assertTrue(p.get_drawings())
                delete_box(p,bid)
                p=d.reload_page(p)
                self.assertEqual(box_list(p),[])
                self.assertNotIn("再編集済み",p.get_text())
                d.close()
    def test_overflow_rollback_and_undo(self):
        session=Session(self.make_doc())
        item=paragraph_at(session.doc[0],pdf.Point(50,70))
        with self.assertRaises(ValueError):
            session.edit(0,lambda d:replace_paragraph(d[0],item,item["rect"],"very long text "*300,item["style"]))
        self.assertIn("Original paragraph",session.doc[0].get_text())
        bid=session.edit(0,lambda d:put_box(d[0],pdf.Rect(40,240,290,330),"Text box",DEFAULT))
        self.assertEqual(box_list(session.doc[0])[0]["id"],bid)
        session.undo(0)
        self.assertEqual(box_list(session.doc[0]),[])
        session.redo(0)
        self.assertEqual(box_list(session.doc[0])[0]["id"],bid)
        session.doc.close()
    def test_gui_inline_edit_and_box(self):
        from PySide6.QtWidgets import QApplication
        from ribbon_app import RibbonEditor
        app=QApplication.instance() or QApplication([])
        win=RibbonEditor()
        win.show()
        win.load_session(self.make_doc())
        app.processEvents()
        self.assertEqual(win.tabs.tabText(1),"ホーム")
        p=win.doc[0]
        q=win.scene_rect(pdf.Rect(49,69,51,71)).center()
        win.apply_selection((q.x(),q.y(),q.x(),q.y()))
        self.assertIsNotNone(win.draft)
        win.draft["editor"].setPlainText("Edited paragraph\nNew line")
        win.commit_draft()
        self.assertIsNone(win.draft)
        self.assertIn("Edited paragraph",win.doc[0].get_text())
        win.set_tool("テキストボックス")
        r=win.scene_rect(pdf.Rect(40,240,290,330))
        win.apply_selection((r.left(),r.top(),r.right(),r.bottom()))
        self.assertIsNotNone(win.draft)
        win.draft["editor"].setPlainText("日本語のボックス")
        win.commit_draft()
        self.assertIsNone(win.draft)
        b=win.selected_box()
        self.assertIsNotNone(b)
        self.assertEqual(b["text"],"日本語のボックス")
        win.edit_selected()
        win.draft["editor"].setPlainText("再編集")
        win.commit_draft()
        self.assertEqual(win.selected_box()["text"],"再編集")
        win.undo()
        self.assertIn("日本語のボックス",win.doc[0].get_text())
        win.thumb_timer.stop()
        win.dirty=False
        win.close()
        app.processEvents()

if __name__=="__main__":
    unittest.main()
