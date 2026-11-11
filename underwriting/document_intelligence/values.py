import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum


class ScalarOutcome(Enum):
    BLANK = "BLANK"
    EXTRACTED = "EXTRACTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


@dataclass(frozen=True)
class ScalarParse:
    outcome: ScalarOutcome
    value: object | None = None


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str | None


@dataclass(frozen=True)
class Percentage:
    points: Decimal


@dataclass(frozen=True)
class Duration:
    count: int
    unit: str


@dataclass(frozen=True)
class TextValue:
    text: str


@dataclass(frozen=True)
class YesNo:
    value: bool


@dataclass(frozen=True)
class CoverFlag:
    included: bool
    amount: Money | None = None


@dataclass(frozen=True)
class EarthquakeZone:
    code: str


@dataclass(frozen=True)
class Occupancy:
    code: str


@dataclass(frozen=True)
class Identifier:
    code: str


_BLANK = ScalarParse(ScalarOutcome.BLANK)
_CURRENCY = {
    "INR": "INR",
    "RS": "INR",
    "RS.": "INR",
    "₹": "INR",
    "USD": "USD",
    "$": "USD",
    "EUR": "EUR",
    "€": "EUR",
    "GBP": "GBP",
    "£": "GBP",
}
_MONEY = re.compile(
    r"^(?:(?P<prefix>INR|USD|EUR|GBP|Rs\.?|₹|\$|£|€)\s*)?"
    r"(?P<num>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?P<suffix>INR|USD|EUR|GBP|Rs\.?))?$",
    re.IGNORECASE,
)
_INDIAN_UNITS = {
    "crore": Decimal("10000000"),
    "crores": Decimal("10000000"),
    "cr": Decimal("10000000"),
    "crs": Decimal("10000000"),
    "lakh": Decimal("100000"),
    "lakhs": Decimal("100000"),
    "lac": Decimal("100000"),
    "lacs": Decimal("100000"),
}
_MONEY_IN_UNITS = re.compile(
    r"^(?:(?P<prefix>INR|USD|EUR|GBP|Rs\.?|₹|\$|£|€)\s*)?"
    r"(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>crores?|crs?|lakhs?|lacs?)\.?$",
    re.IGNORECASE,
)
_YES = {"yes", "y", "true", "covered", "included"}
_OCCUPANCY = {"industrial": "INDUSTRIAL", "non industrial": "NON_INDUSTRIAL"}
_NO = {"no", "n", "false", "not covered", "excluded", "not included"}


def blank() -> ScalarParse:
    return _BLANK


def extracted(value: object) -> ScalarParse:
    return ScalarParse(ScalarOutcome.EXTRACTED, value)


def needs_review(value: object | None = None) -> ScalarParse:
    return ScalarParse(ScalarOutcome.NEEDS_REVIEW, value)


def parse_money(text: str, currency_hint: str | None = None) -> ScalarParse:
    cleaned = re.sub(r"\s*/-\s*$", "", text.strip())
    if not cleaned:
        return blank()
    match = _MONEY.fullmatch(cleaned)
    in_units = _MONEY_IN_UNITS.fullmatch(cleaned) if match is None else None
    if in_units is not None:
        return _money_in_units(in_units, currency_hint)
    if match is None:
        return needs_review()
    amount = _decimal(match.group("num"))
    if amount is None:
        return needs_review()
    prefix = _currency_code(match.group("prefix"))
    suffix = _currency_code(match.group("suffix"))
    if prefix and suffix and prefix != suffix:
        return needs_review()
    currency = prefix or suffix or (currency_hint.upper() if currency_hint else None)
    money = Money(amount, currency)
    if currency is None:
        return needs_review(money)
    return extracted(money)


def _money_in_units(match: re.Match, currency_hint: str | None) -> ScalarParse:
    """An amount written in crores or lakhs. One crore is 1,00,00,000 and one lakh is 1,00,000."""
    number = _decimal(match.group("num"))
    if number is None:
        return needs_review()
    amount = number * _INDIAN_UNITS[match.group("unit").casefold()]
    if amount == amount.to_integral_value():
        amount = amount.to_integral_value()
    currency = _currency_code(match.group("prefix")) or (currency_hint.upper() if currency_hint else None)
    money = Money(amount, currency)
    if currency is None:
        return needs_review(money)
    return extracted(money)


def parse_currency(text: str) -> ScalarParse:
    cleaned = text.strip()
    if not cleaned:
        return blank()
    code = _currency_code(cleaned)
    if code is None:
        return needs_review()
    return extracted(TextValue(code))


def parse_text(text: str, max_len: int = 200) -> ScalarParse:
    cleaned = " ".join(text.split())
    if not cleaned:
        return blank()
    if len(cleaned) > max_len or re.search(r"[A-Za-z]", cleaned) is None:
        return needs_review()
    return extracted(TextValue(cleaned))


def parse_description(text: str) -> ScalarParse:
    return parse_text(text, max_len=1000)


def parse_percentage(text: str) -> ScalarParse:
    cleaned = text.strip()
    if not cleaned:
        return blank()
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", cleaned, re.IGNORECASE)
    if match is None:
        return needs_review()
    return extracted(Percentage(Decimal(match.group(1))))


def parse_duration(text: str) -> ScalarParse:
    cleaned = text.strip()
    if not cleaned:
        return blank()
    match = re.fullmatch(r"(\d+)\s*(day|days|month|months|year|years)", cleaned, re.IGNORECASE)
    if match is None:
        return needs_review()
    unit = match.group(2).casefold().rstrip("s")
    return extracted(Duration(int(match.group(1)), unit))


def parse_date(text: str) -> ScalarParse:
    cleaned = text.strip()
    if not cleaned:
        return blank()
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%d %b %Y"):
        try:
            return extracted(datetime.strptime(cleaned, pattern).date())
        except ValueError:
            continue
    return needs_review()


def parse_yes_no(text: str) -> ScalarParse:
    cleaned = " ".join(text.split()).casefold()
    if not cleaned:
        return blank()
    if cleaned in _YES:
        return extracted(YesNo(True))
    if cleaned in _NO:
        return extracted(YesNo(False))
    return needs_review()


def parse_cover(text: str) -> ScalarParse:
    if re.search(r"\d", text):
        money = parse_money(text)
        if money.outcome is ScalarOutcome.BLANK:
            return blank()
        if money.outcome is ScalarOutcome.NEEDS_REVIEW or not isinstance(money.value, Money):
            return needs_review()
        return extracted(CoverFlag(True, money.value))
    flag = parse_yes_no(text)
    if flag.outcome is not ScalarOutcome.EXTRACTED or not isinstance(flag.value, YesNo):
        return flag
    return extracted(CoverFlag(flag.value.value, None))


def parse_zone(text: str) -> ScalarParse:
    cleaned = " ".join(text.split())
    if not cleaned:
        return blank()
    if re.fullmatch(r"(?:zone\s+)?(?:[0-9]{1,2}|[ivx]{1,6})", cleaned, re.IGNORECASE) is None:
        return needs_review()
    return extracted(EarthquakeZone(cleaned))


def parse_occupancy(text: str) -> ScalarParse:
    cleaned = re.sub(r"[\s-]+", " ", text.strip().casefold())
    if not cleaned:
        return blank()
    code = _OCCUPANCY.get(cleaned)
    if code is None:
        return needs_review()
    return extracted(Occupancy(code))


def parse_risk_code(text: str) -> ScalarParse:
    cleaned = text.strip().upper()
    if not cleaned:
        return blank()
    if re.fullmatch(r"\d{5,7}[A-Z]?|(?:CAR|EAR)-\d{3}", cleaned) is None:
        return needs_review()
    return extracted(Identifier(cleaned))


def parse_pincode(text: str) -> ScalarParse:
    cleaned = re.sub(r"\s+", "", text.strip())
    if not cleaned:
        return blank()
    if re.fullmatch(r"[1-9]\d{5}", cleaned) is None:
        return needs_review()
    return extracted(Identifier(cleaned))


def parse_text_list(text: str) -> ScalarParse:
    return _parse_list(text, _text_token)


def parse_id_list(text: str) -> ScalarParse:
    return _parse_list(text, _id_token)


def canonical(value: object) -> object:
    if isinstance(value, Money):
        return ("money", value.currency, value.amount)
    if isinstance(value, Percentage):
        return ("pct", value.points)
    if isinstance(value, Duration):
        return ("dur", value.count, value.unit)
    if isinstance(value, TextValue):
        return ("text", value.text.casefold())
    if isinstance(value, YesNo):
        return ("yesno", value.value)
    if isinstance(value, CoverFlag):
        amount = canonical(value.amount) if value.amount is not None else None
        return ("cover", value.included, amount)
    if isinstance(value, EarthquakeZone):
        return ("zone", value.code.casefold())
    if isinstance(value, Occupancy):
        return ("occupancy", value.code)
    if isinstance(value, Identifier):
        return ("id", value.code)
    if isinstance(value, date):
        return ("date", value.isoformat())
    if isinstance(value, tuple):
        return ("set", frozenset(canonical(item) for item in value))
    return ("raw", str(value))


def format_value(value: object) -> str:
    if isinstance(value, Money):
        amount = format(value.amount, "f")
        if value.currency:
            return f"{value.currency} {amount}"
        return f"{amount} (currency not stated)"
    if isinstance(value, Percentage):
        return f"{format(value.points, 'f')}%"
    if isinstance(value, Duration):
        unit = value.unit if value.count == 1 else f"{value.unit}s"
        return f"{value.count} {unit}"
    if isinstance(value, TextValue):
        return value.text
    if isinstance(value, YesNo):
        return "Yes" if value.value else "No"
    if isinstance(value, CoverFlag):
        state = "Included" if value.included else "Excluded"
        if value.amount is None:
            return state
        return f"{state}: {format_value(value.amount)}"
    if isinstance(value, EarthquakeZone):
        return value.code
    if isinstance(value, Occupancy):
        return "Industrial" if value.code == "INDUSTRIAL" else "Non-industrial"
    if isinstance(value, Identifier):
        return value.code
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return ", ".join(format_value(item) for item in value)
    return str(value)


def _decimal(num: str) -> Decimal | None:
    if ",," in num or num.startswith(",") or num.endswith(","):
        return None
    plain = num.replace(",", "")
    if re.fullmatch(r"\d+(\.\d+)?", plain) is None:
        return None
    return Decimal(plain)


def _currency_code(token: str | None) -> str | None:
    if token is None:
        return None
    key = token.upper() if token.isascii() else token
    return _CURRENCY.get(key)


def _parse_list(text: str, token) -> ScalarParse:
    cleaned = text.strip()
    if not cleaned:
        return blank()
    parts = [part.strip() for part in re.split(r"[;\n,]", cleaned) if part.strip()]
    if not parts:
        return needs_review()
    values = []
    for part in parts:
        parsed = token(part)
        if parsed.outcome is not ScalarOutcome.EXTRACTED:
            return needs_review()
        if parsed.value not in values:
            values.append(parsed.value)
    if not values:
        return needs_review()
    return extracted(tuple(values))


def _text_token(text: str) -> ScalarParse:
    return parse_text(text, max_len=120)


def _id_token(text: str) -> ScalarParse:
    cleaned = text.strip()
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,79}", cleaned) is None:
        return needs_review()
    if re.search(r"\d", cleaned) is None:
        return needs_review()
    return extracted(TextValue(cleaned))
