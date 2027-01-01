import importlib.util, io, tarfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("privacy_check", ROOT / "release/privacy_check.py"); pc = importlib.util.module_from_spec(spec); spec.loader.exec_module(pc)


class Privacy(unittest.TestCase):
    def found(self, name, text, private=()): return [f[2] for f in pc.scan([(name, text.encode())], private)]
    def test_repository_is_clean(self): self.assertEqual(pc.scan(pc.tracked(ROOT)), [])
    def test_personal_figures_are_caught(self):
        for t in ("- **Your private test portfolio:** dividends go from ₦1,234.56 to ₦2,345.67.", "no repeated rows, and ₦2,345.67 in my portfolio", "Dividends of N500 reached the owner's account"): self.assertTrue(self.found("docs/a.md", t), t)
        self.assertTrue(self.found("data/a.csv", "2031-01-05,ZENDA,BUY,100,12.50")); self.assertTrue(self.found("docs/a.md", "write to zenda.moko@gmail.com"))
        for n in ("a.xlsx", "docs/shot.png", "x/b.sqlite"): self.assertTrue(self.found(n, ""))
    def test_private_list_is_caught_but_not_repeated(self):
        f = pc.scan([("data/a.json", b'{"x": "98,765.43"}')], ("98,765.43",)); self.assertEqual(len(f), 1); self.assertNotIn("98,765", str(f))
    def test_archives_are_opened(self):
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:xz") as t: d = b"my portfolio shows N1,000"; i = tarfile.TarInfo("docs/r.md"); i.size = len(d); t.addfile(i, io.BytesIO(d))
        self.assertEqual(len(pc.scan([("release/files.tar.xz", b.getvalue())])), 1)
    def test_public_market_facts_pass(self):
        for n, t in (("docs/a.md", "Zenda Mills declared ₦1.25 per share; 1,000 shares receive ₦1,250.00."), ("docs/dividends.csv", "id,ZENDA,Zenda Mills Plc,1.25,NGN,final,2031-05-07,2031-06-01"), ("data/notice.json", '"write to the registrar, zendaregistrar@gmail.com"')): self.assertEqual(self.found(n, t), [], t)


if __name__ == "__main__": unittest.main()
