import html

from underwriting.tariff_engine.models import TariffRun


def tariff_html(run: TariffRun | None) -> str:
    if run is None:
        return '<p id="tariff-state">Tariff evaluation has not been run.</p>'
    blocks = "\n".join(_rule_html(item) for item in run.results)
    notice = ""
    if run.calculation_status != "SUCCESS":
        notice = '<p id="tariff-completeness">This evaluation is not a complete premium.</p>'
    return f"""<section id="tariff">
<p>Status <span id="tariff-status">{html.escape(run.calculation_status)}</span></p>
{notice}
<h3>Entered by the underwriter</h3>
{_list("tariff-manual", tuple(f"{name}: {value}" for name, value in run.manual_inputs.items()))}
<h3>Derived inputs</h3>
{_list("tariff-derived", tuple(f"{name}: {value}" for name, value in run.derived_inputs.items()))}
<h3>Missing inputs</h3>
{_list("tariff-missing", run.missing_inputs)}
<h3>Review reasons</h3>
{_list("tariff-review", run.review_reasons)}
<h3>Warnings</h3>
{_list("tariff-warnings", run.warnings)}
<h3>Evaluated rules</h3>
<div id="tariff-rules">
{blocks}
</div>
</section>
"""


def _rule_html(item) -> str:
    body = item.as_dict()
    rows = []
    for key in (
        "formula",
        "rate",
        "rate_unit",
        "premium",
        "currency",
        "excess",
        "limit",
        "chargeable_base",
        "rounding",
    ):
        if key in body:
            rows.append(f"<p>{html.escape(key)}: {html.escape(str(body[key]))}</p>")
    source = body.get("source") or {}
    excerpt = source.get("excerpt", "")
    section = source.get("section")
    document = source.get("document", "")
    page = source.get("page")
    page_text = "null" if page is None else str(page)
    inputs = html.escape(str(body.get("inputs", {})))
    conditions = "".join(f"<li>{html.escape(line)}</li>" for line in body.get("conditions", []))
    return f"""<article class="tariff-rule" id="rule-{html.escape(item.rule_id)}">
<h4>{html.escape(item.rule_id)}</h4>
<p>Rule status <span class="rule-status">{html.escape(item.status)}</span></p>
<p>Verification <span class="rule-verification">{html.escape(item.verification_status)}</span></p>
{''.join(rows)}
<p>Inputs <span class="rule-inputs">{inputs}</span></p>
<ul class="rule-conditions">{conditions}</ul>
<p>Source <span class="rule-source">{html.escape(document)} page {html.escape(page_text)} {html.escape(section or "")}</span></p>
<blockquote class="rule-excerpt">{html.escape(excerpt)}</blockquote>
</article>
"""


def _list(element_id: str, values: tuple[str, ...]) -> str:
    if not values:
        return f'<p id="{element_id}">None</p>'
    items = "".join(f"<li>{html.escape(value)}</li>" for value in values)
    return f'<ul id="{element_id}">{items}</ul>'
