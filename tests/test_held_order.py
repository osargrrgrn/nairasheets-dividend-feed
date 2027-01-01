"""The list of held dividends must not depend on the order documents are read in, and must not hide one year behind another. Fictional issuers."""
import itertools
import json
import random

from collector.assemble import assemble, document_labels, held_list


def rd(no, amount, q="", p="", kind="final", status="proposed", title="CORPORATE ACTION ANNOUNCEMENT", **x):
    return dict({"ticker": "KOLA", "company": "KOLA PLC", "dividend_per_share": amount, "currency": "NGN", "dividend_type": kind, "qualification_date": q, "payment_date": p, "closure_date": "", "announcement_date": "",
                 "registrar": "", "status": status, "source_url": f"https://x/{no}_KOLA_PLC-DOC.pdf", "source_title": f"KOLA PLC-{title}", "confidence": "high", "unverified": []}, **x)


def test_same_amount_in_two_years_is_two_lines():
    a = {"ticker": "KOLA", "currency": "NGN", "dividend_per_share": 2.8, "dividend_type": "final", "qualification_date": "2031-05-02", "payment_date": "2031-05-20"}
    b = dict(a, qualification_date="2032-05-02", payment_date="2032-05-20")
    assert len(held_list([], [a, b], [])) == 2
    assert len(held_list([dict(a)], [a], [])) == 1


def test_every_order_gives_the_same_list_and_labels():
    docs = [rd(1, 2.8, "2031-05-02", "2031-05-20"), rd(2, 2.8, status="declared", title="RESOLUTIONS PASSED AT THE ANNUAL GENERAL MEETING MAY 2031"), rd(3, 1.0, "2032-05-02", "2032-05-20"), rd(4, 1.0, "2032-05-09", "2032-05-20"), rd(5, 0.0, title="EARNINGS")]
    seen = set()
    for o in itertools.permutations(docs):
        r = {x["source_url"]: x for x in o}
        pub, held = assemble(r.values())
        seen.add(json.dumps([held_list([], [], held), document_labels(r, pub, held, lambda x: False)], sort_keys=True))
    assert len(seen) == 1


def test_a_document_that_supports_nothing_is_for_review():
    r = {"u": rd(1, 0.0)}
    assert document_labels(r, [], [], lambda x: False) == {"u": "review"}
    assert document_labels(r, [], [], lambda x: True) == {"u": "non_actionable_noise"}


def test_undated_lines_from_two_documents_are_both_kept():
    a = {"ticker": "KOLA", "currency": "NGN", "dividend_per_share": 0.07, "dividend_type": "dividend", "qualification_date": "", "payment_date": "", "source_url": "u1"}
    assert len(held_list([], [], [a, dict(a, source_url="u2")])) == 2 and len(held_list([dict(a)], [], [a])) == 1
