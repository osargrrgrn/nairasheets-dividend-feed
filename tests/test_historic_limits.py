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


if __name__ == "__main__": unittest.main()
