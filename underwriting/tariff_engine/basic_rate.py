"""Basic rate arithmetic for the CAR and EAR rate schedules."""

from decimal import Decimal

from underwriting.tariff_engine.decimals import text
from underwriting.tariff_engine.schedule import ScheduleItem

_YEAR = 12


def whole_months(count: int | None, unit: str | None, name: str) -> dict:
    if count is None or unit is None:
        return {"status": "MISSING_INPUT", "missing": [name]}
    if count < 0:
        return {"status": "INVALID_INPUT", "reason": f"{name} cannot be negative"}
    unit_name = unit.casefold().rstrip("s")
    if unit_name == "month":
        return {"status": "SUCCESS", "months": count}
    if unit_name == "year":
        return {"status": "SUCCESS", "months": count * _YEAR}
    if unit_name == "day":
        return {
            "status": "NEEDS_REVIEW",
            "reason": f"{name} is given in days; the rate schedule is stated in months and the tariff gives no day count",
            "days": count,
        }
    return {"status": "INVALID_INPUT", "reason": f"{name} unit {unit} is not a month, year, or day"}


def car_basic_rate(item: ScheduleItem, months: int) -> dict:
    rates = item.rates or {}
    minimum = Decimal(rates["minimum_first_3_months"])
    monthly = Decimal(rates["additional_per_month_beyond_3"])
    extra_months = max(months - 3, 0)
    rate = minimum + monthly * extra_months
    return {
        "rate": rate,
        "formula": "minimum rate for the first 3 months + additional rate per month × months beyond 3",
        "intermediates": {
            "minimum_rate_first_3_months": text(minimum),
            "additional_rate_per_month": text(monthly),
            "months": str(months),
            "months_beyond_3": str(extra_months),
        },
    }


def ear_basic_rate(item: ScheduleItem, months: int, testing_months: int) -> dict:
    rates = item.rates or {}
    first = Decimal(rates["first_month_plus_one_month_testing"])
    subsequent = Decimal(rates["per_month_subsequent_10_months"])
    beyond = Decimal(rates["per_month_beyond_12_months"])
    testing = Decimal(rates["per_month_testing_extension_within_policy_period"])
    subsequent_months = min(max(months - 2, 0), 10)
    beyond_months = max(months - 12, 0)
    testing_extension = max(testing_months - 1, 0)
    rate = first + subsequent * subsequent_months + beyond * beyond_months + testing * testing_extension
    return {
        "rate": rate,
        "formula": (
            "column 4 + column 5 × months 3 to 12 + column 6 × months beyond 12 "
            "+ column 7 × testing months beyond the first"
        ),
        "intermediates": {
            "column_4_first_month_plus_one_month_testing": text(first),
            "column_5_rate_per_month": text(subsequent),
            "column_5_months": str(subsequent_months),
            "column_6_rate_per_month": text(beyond),
            "column_6_months": str(beyond_months),
            "column_7_rate_per_month": text(testing),
            "column_7_testing_months_beyond_first": str(testing_extension),
            "months": str(months),
            "testing_months": str(testing_months),
        },
    }
