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
<h4>Excesses</h4>
{_excesses(summary)}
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
<h3>Company rules</h3>
{_company(summary)}
<h3>Guidance retrieved</h3>
{_guidance(summary)}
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


def _excesses(summary: UnderwritingSummary) -> str:
    rows = "".join(
        f'<tr class="excess-line"><td>{_e(label)}</td><td>{_e(excess)}</td><td>{_e(rule_id)}</td></tr>'
        for label, excess, rule_id in summary.premium.excesses
    )
    if not rows:
        return '<p id="excesses">No excess was established. The rate schedule row is needed for most of them.</p>'
    return f'<table id="excesses"><tr><th>Applies to</th><th>Excess</th><th>Rule</th></tr>{rows}</table>'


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


def _company(summary: UnderwritingSummary) -> str:
    company = summary.company
    if company is None:
        return '<p id="company-rules">No company rules are loaded.</p>'
    sample = (
        '<p id="company-sample-notice"><strong>Fictional sample.</strong> These limits are invented for '
        "demonstration. Replace them with your company's own.</p>"
        if company.fictional
        else ""
    )
    level = company.authority_level or "not established"
    rows = "".join(
        f'<tr class="company-finding"><td>{_e(finding.code)}</td><td>{_e(finding.detail)}</td>'
        f"<td>{_e(finding.clause_id)}</td><td>{'yes' if finding.refers else 'no'}</td></tr>"
        for finding in company.findings
    )
    table = (
        f'<table id="company-rules"><tr><th>Check</th><th>Finding</th><th>Clause</th><th>Raises a referral</th></tr>{rows}</table>'
        if rows
        else '<p id="company-rules">No company limit bears on this case as it stands.</p>'
    )
    return f"""{sample}<p>{_e(company.company)}. Authority level needed:
<span id="authority-level">{_e(level)}</span>.</p>
{table}"""


def _guidance(summary: UnderwritingSummary) -> str:
    guidance = summary.guidance
    if guidance is None:
        return '<p id="guidance">Guidance was not retrieved.</p>'
    rows = ""
    for hit in guidance.hits:
        clause = hit.clause
        marks = []
        if clause.confidential:
            marks.append("confidential")
        if clause.fictional:
            marks.append("fictional sample")
        where = f"{clause.source}, {clause.section}"
        rows += (
            f'<tr class="guidance-hit"><td>{_e(clause.clause_id)}</td><td>{_e(clause.kind)}</td>'
            f"<td>{_e(hit.excerpt)}</td><td>{_e(where)}{'<br>' + _e(', '.join(marks)) if marks else ''}</td>"
            f"<td>{_e('; '.join(hit.topics))}</td><td>{hit.score}</td></tr>"
        )
    table = (
        '<table id="guidance"><tr><th>Clause</th><th>Kind</th><th>Text</th><th>Source</th>'
        f"<th>Retrieved for</th><th>Score</th></tr>{rows}</table>"
        if rows
        else '<p id="guidance">Nothing relevant was found.</p>'
    )
    return f"""<p>Searched {guidance.clauses_indexed} clauses, {guidance.company_clauses_indexed} of them from company
documents (<span id="guidance-source">{_e(guidance.company_source)}</span>). The search runs on this machine.
The clauses are shown as found; the application does not interpret them.</p>
{table}"""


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
