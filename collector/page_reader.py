"""Page-by-page PDF reading with selective OCR.

The old reader OCR'd a document only when the WHOLE text layer was shorter than 50 characters. A report with a text cover page and scanned
pages therefore never got OCR, and a dividend on a scanned page was invisible. Here every page is judged on its own: a page with little text
is rasterised at a modest resolution and OCR'd, within a time budget. The result says how much of the document was really read, so
"no amount found" can be told apart from "not fully read"."""
import io, re, subprocess, tempfile, time, os
from pypdf import PdfReader

SPARSE_PAGE_CHARS = 80
WORDING = re.compile(r"dividend|distribution|per\s+(?:ordinary\s+)?(?:share|unit)|\bkobo\b|qualification\s+date|closure\s+of\s+register", re.I)

MAX_LONG_SIDE_PX = 2600   # a very large page (such as 1764 x 2516 pt) is scaled down so the image stays a sensible size

def _dpi_for(pg, dpi):
    try:
        w, h = float(pg.mediabox.width), float(pg.mediabox.height)
        long_pt = max(w, h)
        if long_pt * dpi / 72.0 > MAX_LONG_SIDE_PX:
            return max(70, int(MAX_LONG_SIDE_PX * 72.0 / long_pt))
    except Exception:
        pass
    return dpi

def _ocr_page(pdf_path, page_no, dpi):
    with tempfile.TemporaryDirectory() as d:
        base = os.path.join(d, "p")
        subprocess.run(["pdftoppm", "-r", str(dpi), "-f", str(page_no), "-l", str(page_no), "-png", pdf_path, base], check=True, capture_output=True, timeout=60)
        png = [f for f in os.listdir(d) if f.endswith(".png")]
        if not png: return ""
        out = subprocess.run(["tesseract", os.path.join(d, png[0]), "-", "-l", "eng"], capture_output=True, text=True, check=True, env={**os.environ, "OMP_THREAD_LIMIT":"1"}, timeout=90)
        return out.stdout or ""

def read_pdf(pdf_bytes, budget_s=300, dpi=130, max_ocr_pages=80):
    """Returns (text, stats). stats: pages, text_pages, ocr_pages, ocr_failed, skipped_sparse, complete (bool), wording (dividend wording seen)."""
    t0 = time.time()
    reader = PdfReader(io.BytesIO(pdf_bytes))
    texts = []
    for pg in reader.pages:
        try: texts.append(pg.extract_text() or "")
        except Exception: texts.append("")
    stats = {"pages": len(texts), "text_pages": sum(1 for t in texts if len(t.strip()) >= SPARSE_PAGE_CHARS), "ocr_pages": 0, "ocr_failed": 0, "skipped_sparse": 0}
    sparse = [i for i, t in enumerate(texts) if len(t.strip()) < SPARSE_PAGE_CHARS]
    if sparse:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(pdf_bytes); path = f.name
        try:
            for i in sparse:
                if stats["ocr_pages"] + stats["ocr_failed"] >= max_ocr_pages or time.time() - t0 > budget_s:
                    stats["skipped_sparse"] += 1; continue
                try:
                    ocr = _ocr_page(path, i + 1, _dpi_for(reader.pages[i], dpi))
                    if not ocr.strip():
                        stats["ocr_failed"] += 1
                        continue
                    texts[i] = ocr
                    stats["ocr_pages"] += 1
                except Exception as exc:
                    stats["ocr_failed"] += 1
                    stats.setdefault("ocr_errors", []).append("p%d %s" % (i + 1, type(exc).__name__))
        finally:
            os.unlink(path)
    text = "\n".join(texts)
    stats["complete"] = bool(text.strip()) and stats["ocr_failed"] == 0 and stats["skipped_sparse"] == 0
    stats["wording"] = bool(WORDING.search(text))
    stats["seconds"] = round(time.time() - t0, 1)
    return text, stats
