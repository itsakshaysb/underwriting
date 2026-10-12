from decimal import Decimal

CRORE = Decimal("10000000")
PER_MILLE = Decimal("1000")
HUNDRED = Decimal("100")
ROUNDING = (
    "exact decimal result; the tariff states no rounding method, so the result is not rounded"
)


def D(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def text(value: Decimal) -> str:
    return format(value, "f")
