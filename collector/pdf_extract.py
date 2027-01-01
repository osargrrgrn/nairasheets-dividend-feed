import io
import os
import re
import requests
from pypdf import PdfReader

HEADERS = {
    "User-Agent": "NairaSheetsDividendFeed/1.0 (+public NGX corporate disclosure indexing)"
}

# Minimum characters from pdftotext before we consider it a real text layer.
# Below this threshold the PDF is treated as a scan and OCR is attempted.
MIN_TEXT_CHARS = 50


def _ocr_pdf_bytes(pdf_bytes: bytes) -> str:
    """
    OCR fallback for scanned/image PDFs.
    Rasterises each page and runs pytesseract on it.
    Returns extracted text or empty string on failure.
    """
    try:
        import pytesseract
        import tempfile
        from pdf2image import convert_from_path
        from .page_reader import _dpi_for

        # One page at a time: a long scan turned into pictures all at once can take more memory than the machine has.
        sheets = PdfReader(io.BytesIO(pdf_bytes)).pages
        pages = []
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(pdf_bytes); f.flush()
            for i in range(len(sheets)):
                try:
                    image = convert_from_path(f.name, dpi=_dpi_for(sheets[i], 200), first_page=i + 1, last_page=i + 1)[0]
                    pages.append(pytesseract.image_to_string(image, lang="eng") or "")
                except TimeoutError: raise
                except Exception:
                    pages.append("")
        return "\n".join(pages)

    except ImportError as exc:
        # OCR dependencies not installed — log and return empty
        print(f"[OCR] Dependencies missing ({exc}) — skipping OCR fallback", flush=True)
        return ""
    except TimeoutError: raise
    except Exception as exc:
        print(f"[OCR] Failed: {exc}", flush=True)
        return ""


def download_pdf_text_ex(url: str, budget_s: int = 300):
    """Like download_pdf_text but reads page by page with selective OCR and reports how much was really read."""
    from .page_reader import read_pdf
    r = requests.get(url, timeout=45, headers=HEADERS)
    r.raise_for_status()
    return read_pdf(r.content, budget_s=budget_s)


def _text_cache_path(url: str):
    """Optional on-disk cache of extracted text (set PDF_TEXT_CACHE_DIR). Used only by the isolated rebuild so that re-checking a parser change
    does not repeat the slow download and OCR. Live runs never set it."""
    import hashlib
    import os
    d = os.environ.get("PDF_TEXT_CACHE_DIR")
    if not d:
        return None
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, hashlib.sha1(url.encode("utf-8")).hexdigest() + ".txt")


def download_pdf_text(url: str) -> str:
    cp = _text_cache_path(url)
    if cp and os.path.exists(cp):
        with open(cp, encoding="utf-8") as f:
            return f.read()
    text = _download_pdf_text_uncached(url)
    import os as _os
    if cp and ((text and text.strip()) or _os.environ.get("REBUILD_FROZEN")):
        with open(cp + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(cp + ".tmp", cp)
    return text


def _download_pdf_text_uncached(url: str) -> str:
    r = requests.get(url, timeout=45, headers=HEADERS)
    r.raise_for_status()

    pdf_bytes = r.content
    reader = PdfReader(io.BytesIO(pdf_bytes))

    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except TimeoutError: raise
        except Exception:
            pages.append("")

    text = "\n".join(pages)

    # Patch 36: OCR fallback for scanned/image PDFs.
    # If pypdf extracts fewer than MIN_TEXT_CHARS the PDF has no usable
    # text layer — rasterise and OCR instead.
    if len(text.strip()) < MIN_TEXT_CHARS:
        print(f"[OCR] Text layer too short ({len(text.strip())} chars) — attempting OCR", flush=True)
        ocr_text = _ocr_pdf_bytes(pdf_bytes)
        if ocr_text.strip():
            print(f"[OCR] Success — extracted {len(ocr_text.strip())} chars", flush=True)
            print(f"[OCR] Preview: {ocr_text.strip()[:600]}", flush=True)
            return ocr_text
        else:
            print("[OCR] No text recovered — returning original extraction", flush=True)

    return text


def compact(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
