import io, time, unittest
from collector import historic_dividends as h


def slow(r): time.sleep(5)
def hungry(r): return len(bytearray(900 << 20))
def fine(r): return "READ", dict(name=r[0])


class Limits(unittest.TestCase):
    def test_slow_paper_is_named_not_lost(self):
        k, v = h.bounded(slow, ("zenda.pdf", "https://x/zenda.pdf"), seconds=1); self.assertEqual((k, v["name"]), ("FAILED", "zenda.pdf")); self.assertIn("seconds", v["why"])
    def test_good_paper_passes(self): self.assertEqual(h.bounded(fine, ("a.pdf", "u"))[0], "READ")
    def test_memory_is_capped_and_the_job_goes_on(self):
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(1, initializer=h.guard, initargs=(700,)) as ex: self.assertEqual([r[0] for r in ex.map(run, [("big.pdf", "u"), ("ok.pdf", "u")])], ["FAILED", "READ"])
    def test_scan_is_read_page_by_page(self):
        from unittest.mock import patch
        from pypdf import PdfWriter
        w = PdfWriter(); [w.add_blank_page(200, 200) for _ in range(3)]; b = io.BytesIO(); w.write(b); asked = []
        from collector.pdf_extract import _ocr_pdf_bytes
        try: import pdf2image, pytesseract  # noqa
        except ImportError: self.skipTest("no OCR here")
        def page(path, dpi, first_page, last_page): asked.append((first_page, last_page)); return [first_page]
        with patch("pdf2image.convert_from_path", page), patch("pytesseract.image_to_string", lambda i, lang: f"page {i}"): self.assertEqual(_ocr_pdf_bytes(b.getvalue()), "page 1\npage 2\npage 3")
        self.assertEqual(asked, [(1, 1), (2, 2), (3, 3)])


def run(r): return h.bounded(hungry if r[0] == "big.pdf" else fine, r)




class Reading(unittest.TestCase):
    def test_digits_a_scan_misread(self):
        for a, b in (("On May L3, 2Ot9, dividends", "On May 13, 2019, dividends"), ("26th day of April 2o1g.", "26th day of April 2019."), ("6 May 2020", "6 May 2020"), ("May zz, 2o19", "May zz, 2019")): self.assertEqual(h.clean_dates(a), b)
    def test_other_words_stay(self):
        for t in ("It is so to say, May told us", "March oils sold", "Lots of 50 sold in May so good", "in May 2019 to 30 June 2020", "dividend of 13 kobo on 5 July 2015"): self.assertEqual(h.clean_dates(t), t)
    def test_five_year_summary(self):
        page = "ZENDA MILLS PLC\nFIVE YEAR FINANCIAL SUMMARY\n   2034   2033   2032   2031   2030\nTurnover  9 8 7 6 5\nDividend per share (kobo)   25   20   15   -   10\nNotes"
        self.assertIn("Dividend per share (kobo)  25  20  15  -  10", h.summaries(["cover", page])[0]); self.assertEqual(h.summaries(["Dividend 2030 5", "Five year financial summary\nTurnover 2030 2031 2032"]), [])
    def test_no_dividend_is_stated(self):
        self.assertTrue(h.NONE_PAID.search("The Directors do not recommend the payment of a dividend for the year.")); self.assertTrue(h.NONE_PAID.search("No dividend was declared or paid during the year"))
        self.assertFalse(h.NONE_PAID.search("The Directors recommend a dividend of 5 kobo. Claims are not paid."))
    def test_dividend_with_last_years_figure(self):
        for t in ("a final dividend of N7.50 per share (2032: N6.00)", "dividend of 25 kobo per ordinary share", "The directors propose 30 kobo per share (2033: 20 kobo)"): self.assertTrue(h.PAID.search(t), t)
        self.assertFalse(h.PAID.search("Earnings per share 25 kobo. No dividend."))
    def test_results_form_keeps_both_years(self):
        form = "ZENDA PLC\nCash at End of the Year   5   4\nCORPORATE ACTION\nProposed Bonus     Nil   Nil\nProposed Dividend     N1.40 per share    N1.20 per share\nClosure Date    08/04/33     10/04/32\nDate of Payment    17/05/33    11/05/32\nAGM Date   16/05/33   10/05/32"
        got = h.result_form(["cover", form]); self.assertIn("Closure Date  08/04/33  10/04/32", got); self.assertIn("Date of Payment  17/05/33  11/05/32", got)
        self.assertEqual(h.result_form(["Dividend policy\nThe board decides."]), [])
    def test_only_the_pages_that_matter_are_turned_into_text(self):
        import sys, types; from unittest import mock; seen = []
        a = types.SimpleNamespace(convert_from_path=lambda f, first_page, last_page, **k: seen.append(first_page) or ["x"]); b = types.SimpleNamespace(image_to_string=lambda *x, **k: "read")
        with mock.patch.dict(sys.modules, {"pdf2image": a, "pytesseract": b}): out, none = h.picked_pages("f", [""] * 100)
        self.assertEqual((len(seen), max(seen), out[0], out[50], out[99]), (h.FRONT + h.BACK, 100, "read", "", "read"))
        seen.clear()
        with mock.patch.dict(sys.modules, {"pdf2image": a, "pytesseract": b}): out, none = h.picked_pages("f", ["", "words " * 60, *[""] * 98], deep=True)
        self.assertEqual((len(seen), out[1][:5], out[50], none), (99, "words", "read", 99))
    def test_letters_that_mean_nothing(self): self.assertTrue(h.unreadable_text("qx zv " * 900, 20)); self.assertFalse(h.unreadable_text("Profit for the year " * 200, 20)); self.assertFalse(h.unreadable_text("qx zv " * 900, 2))


if __name__ == "__main__": unittest.main()
