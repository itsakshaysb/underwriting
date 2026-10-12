from underwriting.tariff_engine.models import Rule


def resolve_source(rule: Rule) -> dict:
    return rule.source_reference.as_dict()
