from decimal import Decimal

from underwriting.tariff_engine.decimals import CRORE, HUNDRED, text

_ONE = Decimal(1)


def step_discount(multiple: Decimal, steps: list[dict]) -> Decimal | None:
    for step in steps:
        if "multiple" in step and multiple == Decimal(step["multiple"]):
            return Decimal(step["discount_percent"])
    for step in steps:
        if "above_multiple" in step and multiple > Decimal(step["above_multiple"]):
            return Decimal(step["discount_percent"])
    return None


def volume_discount(sum_insured: Decimal, bands: list[dict]) -> dict:
    crores = sum_insured / CRORE
    for band in bands:
        above = Decimal(band["above_crore"]) if "above_crore" in band else None
        maximum = Decimal(band["max_crore"]) if "max_crore" in band else None
        if above is not None and crores <= above:
            continue
        if maximum is not None and crores > maximum:
            continue
        return {
            "status": "SUCCESS",
            "discount_percent": Decimal(band["discount_percent"]),
            "crores": crores,
        }
    return {
        "status": "NEEDS_REVIEW",
        "reason": "the sum insured is outside the large-project scale of above Rs 100 crore and up to Rs 1500 crore",
        "crores": text(crores),
    }


def apply_percent(base: Decimal, percent_points: Decimal) -> Decimal:
    return base * (_ONE - percent_points / HUNDRED)


def apply_loading(base: Decimal, percent_points: Decimal) -> Decimal:
    return base * (_ONE + percent_points / HUNDRED)


def apply_floor(rate: Decimal, basic: Decimal, floor_percent: Decimal) -> tuple[Decimal, Decimal, bool]:
    floor = basic * floor_percent / HUNDRED
    if rate < floor:
        return floor, floor, True
    return rate, floor, False


def claims_band(ratio_percent: Decimal, bands: list[dict]) -> Decimal | None:
    for band in bands:
        above = Decimal(band["above_percent"]) if "above_percent" in band else None
        maximum = Decimal(band["max_percent"]) if "max_percent" in band else None
        if above is not None and ratio_percent <= above:
            continue
        if maximum is not None and ratio_percent > maximum:
            continue
        return Decimal(band["adjustment_percent"])
    return None


def large_project_net_rate(
    basic_rate: Decimal,
    volume_percent: Decimal,
    voluntary_percent: Decimal,
    floor_percent: Decimal,
) -> dict:
    after_volume = apply_percent(basic_rate, volume_percent)
    after_voluntary = apply_percent(after_volume, voluntary_percent)
    net, floor, floored = apply_floor(after_voluntary, basic_rate, floor_percent)
    return {
        "after_volume": after_volume,
        "after_voluntary": after_voluntary,
        "floor": floor,
        "floored": floored,
        "net_rate": net,
        "formula": "basic × (1 − volume%) × (1 − voluntary%); raise to 30% of basic if lower",
    }
