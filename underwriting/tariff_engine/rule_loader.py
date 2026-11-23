import json
from pathlib import Path

from underwriting.tariff_engine.models import Rule, SourceReference, VerificationStatus

_RULES = Path(__file__).resolve().parent / "rules"
_METHODS = {
    "per_mille_per_annum_on_sum_insured",
    "escalation_chargeable_base",
    "flat_excess",
    "percent_of_claim_with_minimum",
    "percent_premium_and_excess",
    "higher_excess_discount",
    "large_project_net_rate",
    "claims_experience_adjustment",
    "tpl_limit",
    "civil_works_eligibility",
    "jurisdiction_india",
    "cpm_attachment_threshold",
    "fire_protection_excess",
    "schedule_basic_rate",
    "rate_on_limit",
    "earthquake_excess_discount",
    "loading_on_basic_premium",
    "share_of_rule_premium",
    "per_mille_on_value",
    "aog_excess",
    "recorded_only",
}
_STATUSES = {item.value for item in VerificationStatus}
_REQUIRED = (
    "rule_id",
    "policy_type",
    "topic",
    "applicability_conditions",
    "required_inputs",
    "calculation_method",
    "rate_or_factor",
    "limits",
    "excess_conditions",
    "discounts_or_loadings",
    "exceptions",
    "conditions",
    "source_reference",
    "verification_status",
)


class RuleSchemaError(ValueError):
    pass


def load_rules() -> tuple[Rule, ...]:
    rules: list[Rule] = []
    seen: set[str] = set()
    for path in ( _RULES / "car.json", _RULES / "ear.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, list):
            raise RuleSchemaError(f"{path.name} must be a list of rules")
        expected = path.stem.upper()
        for raw in payload:
            rule = validate_rule(raw, path.name)
            if rule.policy_type != expected:
                raise RuleSchemaError(f"{rule.rule_id} is in {path.name} but policy_type is {rule.policy_type}")
            if rule.rule_id in seen:
                raise RuleSchemaError(f"duplicate rule_id {rule.rule_id}")
            seen.add(rule.rule_id)
            rules.append(rule)
    return tuple(rules)


def validate_rule(raw: object, origin: str = "rule") -> Rule:
    if not isinstance(raw, dict):
        raise RuleSchemaError(f"{origin} rule must be an object")
    missing = [key for key in _REQUIRED if key not in raw]
    if missing:
        raise RuleSchemaError(f"{origin} missing {', '.join(missing)}")
    rule_id = _text(raw["rule_id"], "rule_id")
    policy = _text(raw["policy_type"], "policy_type")
    if policy not in {"CAR", "EAR"}:
        raise RuleSchemaError(f"{rule_id} policy_type must be CAR or EAR")
    method = _text(raw["calculation_method"], "calculation_method")
    if method not in _METHODS:
        raise RuleSchemaError(f"{rule_id} calculation_method is not supported")
    status_text = _text(raw["verification_status"], "verification_status")
    if status_text not in _STATUSES:
        raise RuleSchemaError(f"{rule_id} verification_status is not a known state")
    status = VerificationStatus(status_text)
    if status is VerificationStatus.VERIFIED and method == "recorded_only":
        raise RuleSchemaError(f"{rule_id} cannot be VERIFIED without a calculation method")
    source = _source(raw["source_reference"], rule_id)
    review = raw.get("review_reason")
    if review is not None and not isinstance(review, str):
        raise RuleSchemaError(f"{rule_id} review_reason must be text")
    if status is not VerificationStatus.VERIFIED and not review:
        raise RuleSchemaError(f"{rule_id} requires review_reason")
    return Rule(
        rule_id=rule_id,
        policy_type=policy,
        topic=_text(raw["topic"], "topic"),
        applicability_conditions=_strings(raw["applicability_conditions"], "applicability_conditions"),
        required_inputs=_strings(raw["required_inputs"], "required_inputs"),
        calculation_method=method,
        rate_or_factor=_object_or_none(raw["rate_or_factor"], "rate_or_factor"),
        limits=_object_or_none(raw["limits"], "limits"),
        excess_conditions=_strings(raw["excess_conditions"], "excess_conditions"),
        discounts_or_loadings=_object_or_none(raw["discounts_or_loadings"], "discounts_or_loadings"),
        exceptions=_strings(raw["exceptions"], "exceptions"),
        conditions=_strings(raw["conditions"], "conditions"),
        source_reference=source,
        verification_status=status,
        review_reason=review,
    )


def _source(raw: object, rule_id: str) -> SourceReference:
    if not isinstance(raw, dict):
        raise RuleSchemaError(f"{rule_id} source_reference must be an object")
    for key in ("document", "page", "section", "excerpt", "pagination"):
        if key not in raw:
            raise RuleSchemaError(f"{rule_id} source_reference missing {key}")
    page = raw["page"]
    page_source = raw.get("page_source")
    if page is not None:
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise RuleSchemaError(f"{rule_id} page must be a positive whole number or null")
        if not isinstance(page_source, str) or not page_source.startswith("knowledge/tariff/"):
            raise RuleSchemaError(f"{rule_id} page must be null unless page_source names the converted tariff pages")
    elif page_source is not None:
        raise RuleSchemaError(f"{rule_id} page_source is given without a page")
    excerpt = _text(raw["excerpt"], "excerpt")
    extras = raw.get("excerpts", [])
    if not isinstance(extras, list) or not all(isinstance(item, str) and item for item in extras):
        raise RuleSchemaError(f"{rule_id} excerpts must be a list of text")
    version = raw.get("version")
    if version is not None and not isinstance(version, str):
        raise RuleSchemaError(f"{rule_id} version must be text")
    section = raw["section"]
    if section is not None and not isinstance(section, str):
        raise RuleSchemaError(f"{rule_id} section must be text or null")
    return SourceReference(
        document=_text(raw["document"], "document"),
        page=page,
        section=section,
        excerpt=excerpt,
        pagination=_text(raw["pagination"], "pagination"),
        version=version,
        excerpts=tuple(extras),
        page_source=page_source,
    )


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RuleSchemaError(f"{label} must be text")
    return value


def _strings(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise RuleSchemaError(f"{label} must be a list of text")
    return tuple(value)


def _object_or_none(value: object, label: str) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise RuleSchemaError(f"{label} must be an object or null")
    return value
