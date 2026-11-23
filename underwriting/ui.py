"""Shared look of the pages: the style sheet, the top bar, and status badges. Plain HTML and CSS; no scripts."""

import html

_GOOD = {
    "SUCCESS", "COMPLETED", "CONSISTENT", "OK", "READY_FOR_UNDERWRITER_REVIEW", "PROCEED_TO_QUOTE", "PARSED",
    "EXTRACTED", "VERIFIED", "GENERATED", "PROPOSED", "NO_TRIGGER_FOUND", "STANDARD",
}
_WARN = {
    "PARTIAL", "NEEDS_REVIEW", "REFERRAL_TRIGGERS_PRESENT", "REFERRED", "UNDERWRITING_REVIEW", "INFORMATION_INCOMPLETE",
    "MISSING_INPUT", "FLAGGED", "AWAITING_INFORMATION", "REFER_TO_HIGHER_AUTHORITY", "CONFLICT", "DISCREPANCY",
    "LARGE_PROJECT", "SOURCE_UNCLEAR", "NOT_IMPLEMENTED", "UNKNOWN", "SKIPPED", "EMPTY", "UNSUPPORTED",
}
_BAD = {
    "INELIGIBLE", "INVALID_INPUT", "EXTRACTION_FAILED", "FAILED", "BLOCKED", "DECLINE", "OUT_OF_TARIFF", "REFUSED",
    "RULE_NOT_FOUND",
}


def tone(value: str) -> str:
    if value in _GOOD:
        return "good"
    if value in _BAD:
        return "bad"
    if value in _WARN:
        return "warn"
    return "plain"


def badge(value: str, element_id: str | None = None, extra: str = "") -> str:
    """A status shown as a coloured label. The class comes before the id so the id and its text stay together."""
    classes = " ".join(part for part in (extra, "badge", tone(value)) if part)
    ident = f' id="{element_id}"' if element_id else ""
    return f'<span class="{classes}"{ident}>{html.escape(value)}</span>'


def indian_amount(text: str) -> str:
    """'INR 80197000' as 'INR 8,01,97,000', grouped the Indian way. Anything else is returned as given."""
    parts = text.split(" ", 1)
    if len(parts) != 2:
        return text
    currency, number = parts
    whole, _dot, fraction = number.partition(".")
    if not whole.isdigit():
        return text
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    grouped = ",".join(groups + [tail]) if groups else tail
    return f"{currency} {grouped}" + (f".{fraction}" if fraction else "")


def short_name(text: str) -> str:
    """The name before the address in a party field."""
    return text.split(",")[0].strip()


def topbar(current: str = "") -> str:
    cases = ' aria-current="page"' if current == "cases" else ""
    return f"""<header class="topbar no-print">
<a class="brand" href="/">CAR / EAR Underwriting Workbench</a>
<nav><a href="/"{cases}>Cases</a></nav>
</header>"""


STYLE = """<style>
:root {
  --bg: #f4f6f9; --surface: #ffffff; --text: #1d2433; --muted: #5b6475; --border: #d9dee7; --accent: #1f5fbf;
  --accent-soft: #e8f0fc; --head: #eef1f6; --good: #1d7a46; --good-soft: #e3f4ea; --warn: #8a5a00; --warn-soft: #fdf2d8;
  --bad: #b3261e; --bad-soft: #fbe5e3; --plain-soft: #eceff4;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #12161d; --surface: #1b212b; --text: #e6e9ef; --muted: #a2abbb; --border: #2f3846; --accent: #7aa7f0;
    --accent-soft: #1f2c42; --head: #232b37; --good: #7fd3a1; --good-soft: #1c3327; --warn: #f0c46b; --warn-soft: #3a3020;
    --bad: #f19a93; --bad-soft: #3d2322; --plain-soft: #2a313d;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); font: 15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
a { color: var(--accent); }
.topbar { display: flex; align-items: center; justify-content: space-between; gap: 1rem; padding: 0.7rem 1.5rem;
  background: var(--surface); border-bottom: 1px solid var(--border); position: sticky; top: 0; z-index: 5; }
.brand { font-weight: 650; text-decoration: none; color: var(--text); }
.topbar nav a { margin-left: 1rem; text-decoration: none; }
.page { max-width: 90rem; margin: 0 auto; padding: 1.25rem 1.5rem 3rem; }
.layout { display: grid; grid-template-columns: 13rem minmax(0, 1fr); gap: 1.5rem; align-items: start; }
.sidenav { position: sticky; top: 4.2rem; display: flex; flex-direction: column; gap: 0.15rem; font-size: 0.92rem; }
.sidenav a { padding: 0.3rem 0.6rem; border-radius: 6px; text-decoration: none; color: var(--muted); }
.sidenav a:hover { background: var(--accent-soft); color: var(--accent); }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 1rem 1.25rem;
  margin-bottom: 1rem; overflow-x: auto; }
.card > h2:first-child, .card > h1:first-child { margin-top: 0; }
h1 { font-size: 1.45rem; margin: 0.2rem 0 0.8rem; }
h2 { font-size: 1.15rem; margin: 1.2rem 0 0.6rem; }
h3 { font-size: 1rem; margin: 1.1rem 0 0.4rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
h4 { margin: 0.9rem 0 0.3rem; }
.muted { color: var(--muted); }
.facts { display: grid; grid-template-columns: repeat(auto-fill, minmax(12rem, 1fr)); gap: 0.6rem 1.2rem; margin: 0; }
.facts p { margin: 0; }
.facts .label { display: block; font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
.badge { display: inline-block; padding: 0.05rem 0.5rem; border-radius: 999px; font-size: 0.82rem; font-weight: 600;
  background: var(--plain-soft); color: var(--text); white-space: nowrap; }
.badge.good { background: var(--good-soft); color: var(--good); }
.badge.warn { background: var(--warn-soft); color: var(--warn); }
.badge.bad { background: var(--bad-soft); color: var(--bad); }
table { border-collapse: collapse; margin: 0.5rem 0; width: 100%; font-size: 0.92rem; }
th, td { border-bottom: 1px solid var(--border); padding: 0.4rem 0.55rem; text-align: left; vertical-align: top; }
th { background: var(--head); font-weight: 600; }
tr:nth-child(even) td { background: color-mix(in srgb, var(--head) 35%, transparent); }
blockquote { border-left: 3px solid var(--accent); margin: 0.4rem 0; padding: 0.1rem 0.75rem; color: var(--muted); }
article { border: 1px solid var(--border); border-radius: 8px; padding: 0.4rem 0.9rem; margin: 0.6rem 0; }
button { background: var(--accent); color: #fff; border: 0; border-radius: 6px; padding: 0.45rem 0.9rem; font: inherit;
  font-weight: 600; cursor: pointer; }
input, select, textarea { font: inherit; padding: 0.3rem 0.45rem; border: 1px solid var(--border); border-radius: 6px;
  background: var(--surface); color: var(--text); }
form { margin: 0.5rem 0; }
#dashboard { display: grid; grid-template-columns: repeat(auto-fill, minmax(9rem, 1fr)); gap: 0.75rem; margin: 0 0 1rem; }
.tile { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 0.8rem 1rem; }
.tile-number { display: block; font-size: 1.8rem; font-weight: 700; }
#cases { display: block; overflow-x: auto; }
#cases td { white-space: nowrap; }
td.number { text-align: right; font-variant-numeric: tabular-nums; }
#manual-inputs, #case-details { display: grid; grid-template-columns: repeat(auto-fill, minmax(19rem, 1fr)); gap: 0.6rem 1.2rem; }
#manual-inputs > p, #manual-inputs > button, #manual-inputs > datalist, #case-details > button { grid-column: 1 / -1; justify-self: start; }
#manual-inputs label, #case-details label { display: flex; flex-direction: column; gap: 0.2rem; font-size: 0.9rem; }
#manual-inputs input, #manual-inputs select, #case-details input { width: 100%; }
#decision-form label { display: block; margin: 0.4rem 0; }
#decision-form textarea { display: block; width: 100%; max-width: 40rem; height: 5rem; }
.field-error { color: var(--bad); font-weight: 600; }
.notice { background: var(--warn-soft); border-radius: 8px; padding: 0.5rem 0.8rem; }
#documents { padding-left: 1.1rem; }
#documents li { margin: 0.2rem 0; }
.document-id, .file-reference { display: none; }
@media (max-width: 60rem) {
  .layout { grid-template-columns: minmax(0, 1fr); }
  .sidenav { position: static; flex-direction: row; flex-wrap: wrap; }
  .page { padding: 1rem; }
}
@media print {
  form, .no-print, .sidenav { display: none !important; }
  body { background: #fff; color: #000; }
  .layout { display: block; }
  .card { border: 0; padding: 0; }
}
</style>"""
