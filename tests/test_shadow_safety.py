from datetime import date
from unittest import TestCase
from unittest.mock import patch
from io import BytesIO
from pypdf import PdfWriter
from collector import shadow_run, page_reader

BASE = "https://doclib.ngxgroup.com/Financial_NewsDocs/"
TEXT = ("Presco Plc. Period ended 30 June 2025. Proposed Dividend An interim dividend "
        "of N20.00 per ordinary share subject to shareholder approval. "
        "Qualification Date 7 November 2025. Payment Date 21 November 2025.")


class TestSafety(TestCase):
    def check_rows(self, *payloads):
        rows = [dict(url=BASE+str(i)+".pdf", ticker="PRESCO", title="PRESCO PLC") for i in range(len(payloads))]
        data = {row["url"]: val for row,val in zip(rows,payloads)}
        with patch.object(shadow_run,"read",side_effect=data.__getitem__):
            return [r["decision"] for r in shadow_run.screen(rows,lambda item: date(2025,10,1))]

    def test_partial(self):
        for stats in ({"complete":False},{}):
            self.assertEqual(self.check_rows((TEXT,stats)),["review"])
        self.assertEqual(self.check_rows(TEXT+"\nPARTLY_READ"),["review"])

    def test_complete(self):
        self.assertEqual(self.check_rows((TEXT,{"complete":True})),["proposed_preview"])

    def test_conflict(self):
        self.assertEqual(self.check_rows(TEXT,TEXT.replace("20.00","30.00")),["review"]*2)

    def test_two_periods(self):
        self.assertEqual(self.check_rows(TEXT,TEXT.replace("June","September").replace("20.00","10.00")),["proposed_preview"]*2)

    def test_empty_ocr(self):
        w=PdfWriter()
        w.add_blank_page(200,200)
        b=BytesIO()
        w.write(b)
        with patch.object(page_reader,"_ocr_page",return_value="  "):
            _,stats=page_reader.read_pdf(b.getvalue())
        self.assertFalse(stats["complete"])
        self.assertEqual(stats["ocr_failed"],1)


def test_large_page_is_scaled_down():
    from collector import page_reader
    class Box:  # 1764 x 2516 pt page
        width, height = 1764, 2516
    class Pg: mediabox = Box()
    assert page_reader._dpi_for(Pg(), 130) < 130
    class Small:
        class mediabox: width, height = 595, 842
    assert page_reader._dpi_for(Small(), 130) == 130
