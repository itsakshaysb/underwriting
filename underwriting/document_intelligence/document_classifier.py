import re

from underwriting.document_intelligence.models import Classification, ClassificationStatus

_RULES = (
    ("RFQ", (("request for quotation", 4), ("invitation to quote", 4), ("rfq", 3))),
    ("PROPOSAL", (("proposal form", 4), ("insurance proposal", 4), ("proposal", 2))),
    ("BOQ", (("bill of quantities", 4), ("boq", 3))),
    ("SCHEDULE", (("policy schedule", 4), ("schedule of values", 4), ("work schedule", 3))),
    ("RISK_INSPECTION", (("risk inspection", 4), ("site inspection report", 4), ("site inspection", 3))),
    ("ENGINEERING_REPORT", (("engineering report", 4), ("technical report", 3))),
    ("CONTRACT", (("contract agreement", 4), ("conditions of contract", 4), ("works contract", 3), ("contract", 1))),
    ("EQUIPMENT_LIST", (("equipment list", 4), ("schedule of equipment", 4), ("list of equipment", 4))),
)


def classify_text(text: str, manual_type: str) -> Classification:
    sample = text.casefold()
    scores: dict[str, int] = {}
    for label, phrases in _RULES:
        score = 0
        matched: list[str] = []
        ordered = sorted(phrases, key=lambda item: len(item[0]), reverse=True)
        for phrase, weight in ordered:
            if not _present(phrase, sample):
                continue
            if any(phrase in longer for longer in matched):
                continue
            score += weight
            matched.append(phrase)
        if score:
            scores[label] = score
    if not scores:
        return Classification(manual_type, "UNKNOWN", ClassificationStatus.UNKNOWN, None, False)
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_label, top_score = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0
    if second == top_score:
        return Classification(manual_type, "UNKNOWN", ClassificationStatus.NEEDS_REVIEW, None, False)
    confidence = round(min(0.9, 0.55 + 0.08 * (top_score - second)), 2)
    return Classification(
        manual_type,
        top_label,
        ClassificationStatus.CLASSIFIED,
        confidence,
        top_label != manual_type,
    )


def _present(phrase: str, sample: str) -> bool:
    pattern = r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])"
    return re.search(pattern, sample) is not None
