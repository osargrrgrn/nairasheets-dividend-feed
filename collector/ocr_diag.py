"""Read-only: show exactly why a page fails OCR. Prints one OCRDIAG line per page and step with timing, image size and error text."""
import io, os, subprocess, sys, tempfile, time
import requests
from pypdf import PdfReader

def run(cmd, timeout):
    t = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return time.time() - t, p.returncode, (p.stdout or ""), (p.stderr or "")[:200].replace("\n", " ")
    except subprocess.TimeoutExpired:
        return time.time() - t, "TIMEOUT", "", ""

def main():
    urls = [u.strip() for u in open(sys.argv[1]) if u.strip() and not u.startswith("#")]
    for u in urls:
        name = u.split("/")[-1][:50]
        try:
            r = requests.get(u, timeout=60); data = r.content
        except Exception as e:
            print("OCRDIAG", name, "download", type(e).__name__, flush=True); continue
        rd = PdfReader(io.BytesIO(data))
        print("OCRDIAG", name, "bytes", len(data), "pages", len(rd.pages), flush=True)
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(data); path = f.name
        for i, pg in enumerate(rd.pages[:3]):
            try: n = len((pg.extract_text() or "").strip())
            except Exception: n = -1
            try: box = [float(x) for x in pg.mediabox[2:4]]
            except Exception: box = []
            with tempfile.TemporaryDirectory() as d:
                for dpi in (130, 100):
                    t, rc, _, err = run(["pdftoppm", "-r", str(dpi), "-f", str(i+1), "-l", str(i+1), "-png", path, os.path.join(d, "p")], 60)
                    pngs = [x for x in os.listdir(d) if x.endswith(".png")]
                    size = os.path.getsize(os.path.join(d, pngs[0])) if pngs else 0
                    print("OCRDIAG", name, "p", i+1, "textchars", n, "mediabox", box, "pdftoppm dpi", dpi, "secs", round(t,1), "rc", rc, "png_bytes", size, err, flush=True)
                    if pngs: break
                if not pngs: continue
                for lim in ("1", ""):
                    env = dict(os.environ); 
                    if lim: env["OMP_THREAD_LIMIT"] = lim
                    t0 = time.time()
                    try:
                        p = subprocess.run(["tesseract", os.path.join(d, pngs[0]), "-", "-l", "eng"], capture_output=True, text=True, timeout=120, env=env)
                        print("OCRDIAG", name, "p", i+1, "tesseract omp_limit", lim or "none", "secs", round(time.time()-t0,1), "rc", p.returncode, "chars", len(p.stdout.strip()), (p.stderr or "")[:160].replace("\n", " "), flush=True)
                    except subprocess.TimeoutExpired:
                        print("OCRDIAG", name, "p", i+1, "tesseract omp_limit", lim or "none", "TIMEOUT 120s", flush=True)
        os.unlink(path)

if __name__ == "__main__":
    main()
