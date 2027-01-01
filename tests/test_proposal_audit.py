import unittest
from datetime import date
from collector.proposal_audit import audit

URL="https://doclib.ngxgroup.com/Financial_NewsDocs/"
TITLE="Vitafoam Nigeria Plc"
BODY=("Vitafoam Nigeria Plc. Period Ended 30 September 2026. Proposed Dividend "
      "A final dividend of N5.30 per ordinary share subject to shareholder approval. "
      "Qualification Date 12 February 2027. Payment Date 4 March 2027.")


def rows(*texts):
    data={URL+str(i)+".pdf":s for i,s in enumerate(texts)}
    return audit([dict(url=u,title=TITLE) for u in data],data.__getitem__,date(2026,12,27))


class TestProposals(unittest.TestCase):
    def test_preview(self):
        r=rows(BODY)[0]
        self.assertEqual((r["decision"],r["amount"],r["payment"],r["income"]),
                         ("proposed_preview","5.3","2027-03-04",False))

    def test_open_dates(self):
        r=rows(BODY.replace("12 February 2027","To be announced").replace("4 March 2027","To be advised"))[0]
        self.assertEqual((r["decision"],r["qualification"],r["payment"],r["income"]),
                         ("proposed_preview",None,None,False))

    def test_review(self):
        for s in ["",BODY.replace("12 February 2027","illegible"),BODY.replace("5.30","0"),
                  BODY.replace("4 March 2027","31 February 2027"),BODY.replace("2027.","2028.",1),
                  BODY.replace("N5.30","USD 5.30"), BODY.replace("Vitafoam Nigeria","Wema Bank"),
                  BODY+" Another dividend of N1.30 per share.",BODY+" ETF",BODY+" LSE",
                  BODY+" payment date 8 May 2027",BODY+" cancelled", BODY+" revised",BODY+" approved"]:
            with self.subTest(example=s):
                self.assertEqual(rows(s)[0]["decision"],"review")

    def test_past(self):
        r=audit([dict(url=URL+"1.pdf",title=TITLE)],lambda _:BODY,date(2027,3,5))[0]
        self.assertEqual((r["decision"],r["income"]),("review",False))

    def test_pair(self):
        for second in [BODY,BODY.replace("5.30","7.30")]:
            self.assertTrue(all(r["decision"]=="review" for r in rows(BODY,second)))

    def test_same_dates_distinct_periods(self):
        a=BODY.replace("final","interim")
        b=a.replace("September","June").replace("5.30","7.30")
        self.assertEqual([r["decision"] for r in rows(a,b)],["proposed_preview"]*2)

    def test_revision(self):
        batch=[dict(title=TITLE,url=URL+"1.pdf"),dict(title=TITLE+" Change in payment date",url=URL+"2.pdf")]
        result=audit(batch,lambda u: BODY if u.endswith("1.pdf") else "",date(2026,12,27))
        self.assertEqual(result[0]["decision"],"review")

    def test_errors(self):
        def fail(url):
            raise TimeoutError
        result=audit([dict(url=URL+"1.pdf"),dict(url="https://unrelated.example/a.pdf")],fail)
        self.assertEqual([r["decision"] for r in result],["review"]*2)
        self.assertIn("TimeoutError",result[0]["issues"][0])

    def test_dates(self):
        for prefix,mode in [("By Thursday, ","by"),("On or around ","on or around"),("On the Thursday ","on the")]:
            r=rows(BODY.replace("4 March",prefix+"4 March"))[0]
            self.assertEqual((r["payment"],r["timing"]),("2027-03-04",mode))

    def test_credited(self):
        r=rows(BODY.replace("Payment Date 4 March","Dividends will be credited to bank accounts on Thursday, 4th March,"))[0]
        self.assertEqual(r["payment"],"2027-03-04")

class TestCoverage(unittest.TestCase):
    def test_preserve_exact_same_day(self):
        from collector.check_coverage import compare
        ref=[dict(ticker="PRESCO",amount=a,qual="2025-11-07",pay="2025-11-21",
                  url="",corroboration="") for a in ["20","10"]]
        feed=[dict(ticker="PRESCO",currency="NGN",dividend_per_share="10",
                   qualification_date="2025-11-07",payment_date="2025-11-21",event_id="one")]
        self.assertEqual([r[4] for r in compare(ref,feed)],["missing","exact"])
