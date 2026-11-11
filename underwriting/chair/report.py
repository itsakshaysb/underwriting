import html

from underwriting.chair.summary import DECISION_NOTE, UnderwritingSummary


def summary_html(summary: UnderwritingSummary | None) -> str:
    if summary is None:
        return '<p id="summary-state">The underwriting summary has not been run.</p>'
    premium = summary.premium
    total = f"{premium.currency} {premium.total}" if premium.total is not None else "not given"
    classification = summary.classification
    share = classification.civil_works_share_percent
    return f"""<section id="summary">
<p>Summary status <span id="summary-status">{_e(summary.status)}</span></p>
<p id="summary-decision-note">{_e(DECISION_NOTE)}</p>
<p>Generated <span id="summary-generated">{_e(summary.generated_at.isoformat(timespec="seconds"))}</span>.
<a id="summary-json" href="/cases/{_e(summary.case_id)}/summary.json">Download as JSON</a></p>
<h3>Missing information</h3>
{_list("summary-missing", summary.missing_information)}
<h3>Policy type</h3>
<p>Selected <span id="classification-selected">{_e(classification.selected)}</span>,
tariff indication <span id="classification-indicated">{_e(classification.indicated)}</span>,
<span id="classification-status">{_e(classification.status)}</span>{f", civil works {_e(share)}% of contract value" if share else ""}.</p>
{_list("classification-reasons", classification.reasons)}
<h3>Earthquake zone</h3>
<p>Zone <span id="zone-value">{_e(summary.zone.zone or "not established")}</span>
(<span id="zone-status">{_e(summary.zone.status)}</span>): <span id="zone-detail">{_e(summary.zone.detail)}</span></p>
<h3>Exposures</h3>
{_exposures(summary)}
<h3>Indicative tariff premium</h3>
<p>Rating basis <span id="premium-regime">{_e(premium.regime)}</span>.
Total <span id="premium-total">{_e(total)}</span>.</p>
<p id="premium-statement">{_e(premium.statement)}</p>
{_premium_lines(summary)}
<h4>Needs attention</h4>
{_list("premium-attention", premium.attention)}
<h3>Add-ons</h3>
<p id="addon-note">{_e(summary.addons.reference_note)}</p>
{_addons(summary)}
<h3>Documents generally asked for</h3>
<p>On the case</p>
{_list("checklist-present", summary.checklist.present)}
<p>Not on the case</p>
{_list("checklist-missing", summary.checklist.missing)}
<p>Cannot be checked by document type</p>
{_list("checklist-unchecked", summary.checklist.not_checkable)}
<h3>Referral reasons</h3>
<p>Referral <span id="referral-status">{_e(summary.referral.status)}</span></p>
{_referral(summary)}
<h3>Language-model commentary</h3>
{_commentary(summary)}
</section>
"""


def _exposures(summary: UnderwritingSummary) -> str:
    if not summary.exposures:
        return '<p id="exposures">None identified from the facts on the case.</p>'
    rows = "".join(
        f'<tr class="exposure" id="exposure-{_e(item.code)}"><td>{_e(item.title)}</td><td>{_e(item.detail)}</td>'
        f"<td>{_e(item.basis)}</td><td>{_e(item.tariff_reference or '')}</td></tr>"
        for item in summary.exposures
    )
    return f'<table id="exposures"><tr><th>Exposure</th><th>Fact</th><th>Where the fact comes from</th><th>Tariff clause</th></tr>{rows}</table>'


def _premium_lines(summary: UnderwritingSummary) -> str:
    lines = summary.premium.lines
    if not lines:
        return '<p id="premium-lines">No premium lines.</p>'
    rows = "".join(
        f'<tr class="premium-line" id="premium-{_e(line.rule_id)}"><td>{_e(line.label)}</td><td>{_e(line.status)}</td>'
        f"<td>{_e(line.premium or '')}</td><td>{_e(line.after_discount or '')}</td>"
        f"<td>{'yes' if line.included else 'no'}</td><td>{_e(line.note)}</td></tr>"
        for line in lines
    )
    return (
        '<table id="premium-lines"><tr><th>Line</th><th>Rule status</th><th>Premium (INR)</th>'
        f"<th>After higher-excess discount</th><th>In total</th><th>Basis</th></tr>{rows}</table>"
    )


def _addons(summary: UnderwritingSummary) -> str:
    addons = summary.addons
    if not addons.requested:
        body = '<p id="addons-requested">No add-on was identified as requested on this case.</p>'
    else:
        rows = ""
        for item in addons.requested:
            reference = item.reference or {}
            row = item.tariff_row or {}
            annex = ""
            if row:
                annex = f"{row['cover']}: group {' / '.join(row['group_codes']) or 'none printed'}, rate {row['rates_as_printed']}"
            rows += (
                f'<tr class="addon"><td>{_e(item.requested)}</td><td>{_e(item.status)}</td>'
                f"<td>{_e(reference.get('cover', ''))}</td><td>{_e(reference.get('remark', ''))}</td>"
                f"<td>{_e(annex)}</td><td>{_e('; '.join(item.notes))}</td></tr>"
            )
        body = (
            '<table id="addons-requested"><tr><th>Requested</th><th>Reference position</th><th>Reference entry</th>'
            f"<th>Reference remark</th><th>Tariff annex row</th><th>Notes</th></tr>{rows}</table>"
        )
    reference_rows = "".join(
        f"<tr><td>{_e(row['cover'])}</td><td>{_e(row['position'])}</td><td>{_e(row['remark'])}</td></tr>"
        for row in addons.reference_list
    )
    return f"""{body}
<details id="addon-reference"><summary>Full reference list for {_e(addons.policy_type)} ({len(addons.reference_list)} entries)</summary>
<table><tr><th>Cover</th><th>Position</th><th>Remark</th></tr>{reference_rows}</table>
</details>"""


def _referral(summary: UnderwritingSummary) -> str:
    if not summary.referral.reasons:
        return '<p id="referral-reasons">None.</p>'
    rows = "".join(
        f'<tr class="referral-reason"><td>{_e(reason.code)}</td><td>{_e(reason.reason)}</td><td>{_e(reason.basis)}</td></tr>'
        for reason in summary.referral.reasons
    )
    return f'<table id="referral-reasons"><tr><th>Code</th><th>Reason</th><th>Basis</th></tr>{rows}</table>'


def _commentary(summary: UnderwritingSummary) -> str:
    commentary = summary.commentary
    text = ""
    if commentary.text:
        paragraphs = "".join(f"<p>{_e(part)}</p>" for part in commentary.text.split("\n\n"))
        text = f'<div id="commentary-text">{paragraphs}</div>'
    return (
        f'<p>Commentary <span id="commentary-status">{_e(commentary.status)}</span>. '
        f'<span id="commentary-note">{_e(commentary.note)}</span></p>{text}'
    )


def _list(element_id: str, values) -> str:
    if not values:
        return f'<p id="{element_id}">None</p>'
    items = "".join(f"<li>{_e(value)}</li>" for value in values)
    return f'<ul id="{element_id}">{items}</ul>'


def _e(value: object) -> str:
    return html.escape(str(value))
