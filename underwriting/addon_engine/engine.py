"""Match the covers a case asks for against the reference add-on list and the tariff's annex of additional covers.

The reference list says what is generally given. It is reference only and decides nothing.
"""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from underwriting.document_intelligence.models import FieldStatus, StructuredRisk
from underwriting.document_intelligence.values import TextValue
from underwriting.tariff_engine.decimals import CRORE, text
from underwriting.tariff_engine.models import EvaluationInputs

_DATA = Path(__file__).resolve().parent / "data"
_STOP = {
    "cover", "covers", "clause", "with", "without", "and", "of", "the", "for", "to", "in", "up", "upto", "or",
    "including", "incl", "limit", "per", "occurrence", "as", "be", "at", "on", "any", "due", "added", "during",
    "cost",
}
_SYNONYMS = (
    (r"t\.?\s*p\.?\s*l\.?", "third party liability"),
    (r"\bosp\b", "owner surrounding property"),
    (r"\bowners?['’]?\b", "owner"),
    (r"\brod\b", "removal debris"),
    (r"\bem[pc]\b", "extended maintenance"),
    (r"50\s*[:/]\s*50", "fiftyfifty"),
    (r"72\s*(hrs?|hours?)\.?", "seventytwohours"),
    (r"\bcustoms?\b", "customs"),
    (r"minimi[sz]ation", "minimisation"),
    (r"\bde\s*-?\s*(\d)\b", r"de\1"),
    (r"\bcpm\b", "contractor plant machinery"),
    (r"\bfees?\b", "fees"),
    (r"\bcosts?\b", "cost"),
    (r"\bexpenses?\b", "expenses"),
)


_CRORE = Decimal("10000000")
_LAKH = Decimal("100000")
# The annex row, the case input that settles its tier, and each tier as (upper bound, group code).
# The bounds are the ones printed in the row's Limits column; a test checks them against that text.
TIERS: dict[str, tuple[str, str, tuple[tuple[Decimal | None, str], ...]]] = {
    "f)": ("debris_limit", "amount", ((50 * _LAKH, "O"), (10 * _CRORE, "A"), (25 * _CRORE, "B"), (None, "C"))),
    "i)": ("requested_tpl", "amount", ((10 * _CRORE, "A"), (25 * _CRORE, "B"))),
    "k)": ("escalation_percent", "percent", ((Decimal(10), "A"), (Decimal(50), "B"))),
    "r)": ("customs_amount", "amount", ((10 * _CRORE, "O"), (30 * _CRORE, "A"), (None, "C"))),
    "d)": ("reinstatement_percent", "percent", ((Decimal(10), "O"), (Decimal(50), "A"), (Decimal(100), "B"))),
    "m)": ("expediting_claim_percent", "percent", ((Decimal(30), "O"), (None, "A"))),
}
# Surrounding property: the group follows the limit as a share of the sum insured and whether FLEXA perils are covered.
SURROUNDING_TIERS = {
    (False, False): "A",  # up to 10% of the policy sum insured, without FLEXA
    (False, True): "B",  # up to 10%, with FLEXA
    (True, False): "C",  # above 10%, without FLEXA
    (True, True): "D",  # above 10%, with FLEXA
}
_SURROUNDING_SHARE = Decimal(10)


def _surrounding_tier(inputs: EvaluationInputs) -> tuple[str | None, str]:
    limit, insured = inputs.surrounding_limit, inputs.sum_insured
    if limit is None or insured is None:
        return None, "the surrounding property limit and the sum insured settle the group code"
    if inputs.surrounding_flexa is None:
        return None, "whether the surrounding property is covered for FLEXA perils settles the group code"
    if limit.currency != "INR" or insured.currency != "INR" or insured.amount <= 0:
        return None, "the limit and the sum insured are not both in INR"
    share = limit.amount * 100 / insured.amount
    code = SURROUNDING_TIERS[(share > _SURROUNDING_SHARE, inputs.surrounding_flexa)]
    flexa = "with" if inputs.surrounding_flexa else "without"
    return code, f"group {code} for a limit of {text(share.normalize())}% of the sum insured, {flexa} FLEXA"


def resolve_tier(letter: str, inputs: EvaluationInputs) -> tuple[str | None, str]:
    """The group code for a tiered annex row, from the limit on the case. None when the limit does not settle it."""
    if letter == "a)":
        return _surrounding_tier(inputs)
    if letter not in TIERS:
        return None, "the case holds no input that settles the group code"
    name, kind, tiers = TIERS[letter]
    held = getattr(inputs, name)
    if held is None:
        return None, "the limit that settles the group code is not on the case"
    if kind == "amount":
        if held.currency != "INR":
            return None, "the limit is not in INR"
        value = held.amount
        shown = f"Rs {text(value)}"
    else:
        value = held
        shown = f"{text(value)}%"
    for bound, code in tiers:
        if bound is None or value <= bound:
            return code, f"group {code} for {shown}"
    return None, f"{shown} is above the highest tier printed for this cover"


@dataclass(frozen=True)
class AddOn:
    requested: str
    origin: str
    status: str
    reference: dict | None
    reference_candidates: tuple[str, ...]
    tariff_row: dict | None
    extra_rate_per_mille: str | None
    notes: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "requested": self.requested,
            "origin": self.origin,
            "status": self.status,
            "reference": self.reference,
            "reference_candidates": list(self.reference_candidates),
            "tariff_row": self.tariff_row,
            "extra_rate_per_mille": self.extra_rate_per_mille,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class AddOnResult:
    policy_type: str
    requested: tuple[AddOn, ...]
    large_project: bool
    extras_per_mille: str
    extras_pending: tuple[str, ...]
    reference_note: str
    reference_list: tuple[dict, ...]
    annex_source: dict

    def as_dict(self) -> dict:
        return {
            "policy_type": self.policy_type,
            "requested": [item.as_dict() for item in self.requested],
            "large_project": self.large_project,
            "extras_per_mille": self.extras_per_mille,
            "extras_pending": list(self.extras_pending),
            "reference_note": self.reference_note,
            "reference_list": list(self.reference_list),
            "annex_source": self.annex_source,
        }


@lru_cache(maxsize=1)
def _reference() -> dict:
    return json.loads((_DATA / "reference_positions.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _annex() -> dict:
    return json.loads((_DATA / "additional_covers.json").read_text(encoding="utf-8"))


def tokens(name: str) -> frozenset[str]:
    lowered = name.lower().split("n.b")[0]
    for pattern, replacement in _SYNONYMS:
        lowered = re.sub(pattern, replacement, lowered)
    return frozenset(word for word in re.findall(r"[a-z0-9]+", lowered) if word not in _STOP)


def best_match(name: str, candidates: list[tuple[str, dict]]) -> tuple[dict | None, tuple[str, ...]]:
    """The candidate whose wording matches best. A tie between different candidates returns none of them."""
    wanted = tokens(name)
    if not wanted:
        return None, ()
    scored = []
    for label, body in candidates:
        own = tokens(label)
        shared = wanted & own
        if not shared:
            continue
        overlap = Decimal(len(shared)) / Decimal(len(wanted | own))
        if shared == wanted or shared == own or overlap >= Decimal("0.6"):
            scored.append((overlap, label, body))
    if not scored:
        return None, ()
    top = max(score for score, _label, _body in scored)
    leaders = [(label, body) for score, label, body in scored if score == top]
    if len(leaders) > 1:
        return None, tuple(label for label, _body in leaders)
    return leaders[0][1], ()


def requested_covers(risk: StructuredRisk, inputs: EvaluationInputs) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    covers = risk.requested_covers
    if covers.status is FieldStatus.EXTRACTED and isinstance(covers.value, tuple):
        for value in covers.value:
            if isinstance(value, TextValue):
                found.append((value.text, "requested covers in the documents"))
    flags = (
        (inputs.requested_tpl is not None, "Third party liability"),
        (inputs.escalation_percent is not None, "Escalation costs"),
        (inputs.debris_limit is not None, "Removal of debris"),
        (inputs.surrounding_limit is not None, "Owner surrounding property"),
        (inputs.air_freight_selected is True, "Expediting cost including air freight"),
        (inputs.customs_selected is True, "Additional customs duty"),
        (inputs.reinstatement_percent is not None, "Free automatic reinstatement clause"),
        (inputs.expediting_claim_percent is not None or inputs.expediting_limit is not None, "Expediting cost including air freight"),
        (inputs.cpm_selected is True, "CPM cover"),
        (risk.maintenance_period.status is FieldStatus.EXTRACTED, "Extended maintenance cover"),
    )
    for present, name in flags:
        if not present:
            continue
        if any(tokens(name) <= tokens(existing) or tokens(existing) <= tokens(name) for existing, _origin in found):
            continue
        found.append((name, "a cover field or input of the case"))
    return found


def assess_addons(policy_type: str, risk: StructuredRisk, inputs: EvaluationInputs) -> AddOnResult:
    reference = _reference()
    annex = _annex()[policy_type]
    extras = annex["extra_rate_per_mille_by_group"]
    reference_rows = [(row["cover"], row) for row in reference[policy_type]]
    annex_rows = [(row["cover"], row) for row in annex["rows"]]
    large = (
        inputs.sum_insured is not None
        and inputs.sum_insured.currency == "INR"
        and inputs.sum_insured.amount > 100 * CRORE
    )
    assessed: list[AddOn] = []
    total = Decimal(0)
    pending: list[str] = []
    for name, origin in requested_covers(risk, inputs):
        matched, candidates = best_match(name, reference_rows)
        row, _row_candidates = best_match(name, annex_rows)
        notes: list[str] = []
        rate = None
        if row is not None:
            codes = row["group_codes"]
            if len(codes) == 1 and codes[0] in extras:
                rate = extras[codes[0]]
                if large:
                    total += Decimal(rate)
            elif large:
                code, why = resolve_tier(row["letter"], inputs)
                if code is not None and code in extras:
                    rate = extras[code]
                    total += Decimal(rate)
                    notes.append(f"{why}, from the limits printed in the annex: {row['limits']}")
                else:
                    pending.append(f"{row['cover']}: {why} ({row['limits']}: {' / '.join(codes) or 'none printed'})")
            if not large:
                notes.append("the annex extra rates apply only above Rs 100 crore")
        elif large:
            notes.append("not listed in the annex of additional covers; the tariff says reference may be made to the Committee")
        if matched is None and candidates:
            status = "REFERENCE_AMBIGUOUS"
            notes.append("more than one reference entry matches equally; none was chosen")
        elif matched is None:
            status = "NOT_IN_REFERENCE_LIST"
        else:
            status = {
                "AGREED_WITH_TERMS": "REFERENCE_AGREED_WITH_TERMS",
                "NOT_AGREED": "REFERENCE_NOT_AGREED",
                "REFER": "REFERENCE_SAYS_REFER",
                "NOT_STATED": "REFERENCE_HAS_NO_REMARK",
            }[matched["position"]]
        assessed.append(AddOn(name, origin, status, matched, candidates, row, rate, tuple(notes)))
    return AddOnResult(
        policy_type=policy_type,
        requested=tuple(assessed),
        large_project=bool(large),
        extras_per_mille=text(total),
        extras_pending=tuple(pending),
        reference_note=reference["source"]["note"],
        reference_list=tuple(reference[policy_type]),
        annex_source=annex["source"],
    )
