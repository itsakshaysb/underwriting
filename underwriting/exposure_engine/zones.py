"""Earthquake zone by pincode, from the Eq Zone sheet of the supplied workbook."""

import csv
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from underwriting.document_intelligence.models import FieldStatus, StructuredRisk
from underwriting.document_intelligence.values import EarthquakeZone, Identifier
from underwriting.tariff_engine.models import EvaluationInputs

_DATA = Path(__file__).resolve().parent / "data" / "eq_zones.csv"
SOURCE = "master-files/EAR CAR Addons EQ Rate.xlsx, sheet Eq Zone"
_ZONES = {"I": "I", "II": "II", "III": "III", "IV": "IV", "1": "I", "2": "II", "3": "III", "4": "IV"}


@dataclass(frozen=True)
class ZoneLookup:
    pincode: str
    status: str
    zone: str | None = None
    district: str | None = None
    state: str | None = None
    detail: str = ""

    def as_dict(self) -> dict:
        return {
            "pincode": self.pincode,
            "status": self.status,
            "zone": self.zone,
            "district": self.district,
            "state": self.state,
            "detail": self.detail,
            "source": SOURCE,
        }


@lru_cache(maxsize=1)
def _table() -> dict[str, tuple[str, str, str, str]]:
    with _DATA.open(newline="", encoding="utf-8") as handle:
        return {
            row["pincode"]: (row["zone"], row["district"], row["state"], row["status"])
            for row in csv.DictReader(handle)
        }


def lookup_pincode(pincode: str) -> ZoneLookup:
    cleaned = re.sub(r"\s+", "", pincode)
    if re.fullmatch(r"[1-9]\d{5}", cleaned) is None:
        return ZoneLookup(pincode, "INVALID", detail="a pincode is six digits")
    found = _table().get(cleaned)
    if found is None:
        return ZoneLookup(cleaned, "NOT_FOUND", detail="the pincode is not in the usable rows of the Eq Zone sheet")
    zone, district, state, status = found
    if status != "OK":
        return ZoneLookup(
            cleaned,
            "CONFLICT",
            district=district,
            state=state,
            detail=f"the Eq Zone sheet gives more than one zone for this pincode: {zone}",
        )
    return ZoneLookup(cleaned, "OK", zone, district, state)


def normal_zone(code: str) -> str:
    token = re.sub(r"^ZONE\s+", "", code.strip().upper())
    return _ZONES.get(token, token)


@dataclass(frozen=True)
class ZoneResolution:
    zone: str | None
    origin: str
    stated: str | None
    lookup: ZoneLookup | None
    status: str
    detail: str

    def as_dict(self) -> dict:
        return {
            "zone": self.zone,
            "origin": self.origin,
            "stated_in_documents": self.stated,
            "pincode_lookup": self.lookup.as_dict() if self.lookup else None,
            "status": self.status,
            "detail": self.detail,
        }


def resolve_zone(risk: StructuredRisk, manual: dict[str, str]) -> ZoneResolution:
    """Settle the earthquake zone without choosing between sources that disagree."""
    stated = None
    if risk.earthquake_zone.status is FieldStatus.EXTRACTED and isinstance(risk.earthquake_zone.value, EarthquakeZone):
        stated = normal_zone(risk.earthquake_zone.value.code)
    pincode = manual.get("pincode")
    if pincode is None and risk.pincode.status is FieldStatus.EXTRACTED and isinstance(risk.pincode.value, Identifier):
        pincode = risk.pincode.value.code
    lookup = lookup_pincode(pincode) if pincode else None
    entered = manual.get("earthquake_zone")
    if entered:
        return ZoneResolution(entered, "entered by the underwriter", stated, lookup, "OK", "the zone was entered by the underwriter")
    listed = lookup.zone if lookup is not None and lookup.status == "OK" else None
    if stated and listed and stated != listed:
        return ZoneResolution(
            None,
            "none",
            stated,
            lookup,
            "CONFLICT",
            f"the documents state Zone {stated} and the Eq Zone sheet gives Zone {listed} for pincode {lookup.pincode}",
        )
    if stated:
        return ZoneResolution(stated, "stated in the documents", stated, lookup, "OK", f"Zone {stated} is stated in the documents")
    if listed:
        assert lookup is not None
        return ZoneResolution(
            listed,
            "pincode list",
            None,
            lookup,
            "OK",
            f"Zone {listed} for pincode {lookup.pincode} ({lookup.district}, {lookup.state}), from the Eq Zone sheet",
        )
    if lookup is not None and lookup.status != "OK":
        status = "CONFLICT" if lookup.status == "CONFLICT" else "UNKNOWN"
        return ZoneResolution(None, "none", None, lookup, status, lookup.detail)
    return ZoneResolution(None, "none", None, lookup, "UNKNOWN", "no earthquake zone and no pincode were provided")


def apply_zone(inputs: EvaluationInputs, resolution: ZoneResolution) -> None:
    if resolution.status == "CONFLICT":
        inputs.earthquake_zone = None
        inputs.blocked["earthquake_zone"] = f"CONFLICT ({resolution.detail})"
        return
    if resolution.zone is None:
        return
    inputs.earthquake_zone = resolution.zone
    inputs.blocked.pop("earthquake_zone", None)
    if resolution.origin == "pincode list":
        inputs.derived["earthquake_zone"] = resolution.detail
