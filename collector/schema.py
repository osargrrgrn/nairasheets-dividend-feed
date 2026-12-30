from dataclasses import dataclass, asdict, field
from typing import Optional

@dataclass
class DividendEvent:
    event_id: str
    ticker: str
    company: str
    dividend_per_share: float
    currency: str
    dividend_type: str
    qualification_date: str
    payment_date: str
    closure_date: str = ""
    announcement_date: str = ""
    registrar: str = ""
    status: str = "declared"
    source_url: str = ""
    source_title: str = ""
    last_verified: str = ""
    confidence: str = "high"
    # How the two dates are tied together: "one_document" when a single official document states both, "linked" when they come from different documents.
    # A long wait between them is normal for a delayed payment and suspicious for two dividends joined by mistake; this says which it can be.
    date_evidence: str = ""
    unverified: list = field(default_factory=list)  # field-level provenance: fields not read from this document or in conflict

    def to_dict(self):
        return asdict(self)

PENDING_FIELDS_EXTRA = ["unverified"]

CSV_FIELDS = [
    "event_id",
    "ticker",
    "company",
    "dividend_per_share",
    "currency",
    "dividend_type",
    "qualification_date",
    "payment_date",
    "closure_date",
    "announcement_date",
    "registrar",
    "status",
    "source_url",
    "source_title",
    "last_verified",
    "confidence",
    "date_evidence",
]
