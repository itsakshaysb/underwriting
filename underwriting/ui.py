"""Shared look of the pages: the page shell, the style sheet, the bars, and status badges. Plain HTML and CSS; no scripts.

The rules for changing it are in UX_UI_REQUIREMENTS.md.
"""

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
    """The name before the address in a party field.

    A field that is a list of parties ("Principal, Contractor and Sub-contractors") is kept whole:
    cutting it at the first comma would show only the first party.
    """
    parts = text.split(",")
    if len(parts) > 1 and " and " in parts[-1] and not any(ch.isdigit() for ch in text):
        return text.strip()
    return parts[0].strip()


def topbar(current: str = "") -> str:
    cases = ' aria-current="page"' if current == "cases" else ""
    return f"""<header class="nav no-print">
<a class="mark" href="/">Underwriting</a>
<nav aria-label="Main"><a href="/"{cases}>Cases</a></nav>
</header>"""


def local_nav(title: str, sections: list[tuple[str, str]]) -> str:
    """A second bar under the top bar, as on a product page: the case's name and links to its sections."""
    links = "".join(f'<a href="#{anchor}">{html.escape(label)}</a>' for anchor, label in sections)
    return f"""<nav class="localnav no-print" aria-label="Sections of this case">
<div class="localnav-inner">
<span class="localnav-title">{html.escape(title)}</span>
<div class="localnav-links">{links}</div>
</div>
</nav>"""


def page(title: str, body: str, current: str = "", subnav: str = "", wide: bool = False) -> str:
    """Every page: the document head, the top bar, an optional section bar, and the content.

    A wide page (the cases list) gets more room for its table.
    """
    main = '<main class="wide">' if wide else "<main>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>{STYLE}</head>
<body>
{topbar(current)}
{subnav}
{main}
{body}
</main>
</body>
</html>
"""


# The look follows the restyle made in Cursor (light canvas, translucent bars, white panels, blue actions).
# Additions here: status badges, the section bar, the overview grid, tables that scroll inside their panel,
# and fixes for phone widths.
STYLE = """<style>
:root { color-scheme: light; }
* { box-sizing: border-box; }
html { background: #f5f5f7; scroll-padding-top: 116px; }
body {
  margin: 0; background: #f5f5f7; color: #1d1d1f;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  font-size: 17px; line-height: 1.47;
  -webkit-font-smoothing: antialiased;
}
.nav {
  position: sticky; top: 0; z-index: 20;
  display: flex; align-items: center; justify-content: space-between;
  height: 48px; padding: 0 22px;
  background: rgba(251, 251, 253, 0.82);
  backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 1px solid rgba(0, 0, 0, 0.08);
}
.mark { color: #1d1d1f; text-decoration: none; font-weight: 600; letter-spacing: -0.02em; padding: 12px 0; }
.nav nav a { color: #1d1d1f; text-decoration: none; font-size: 14px; padding: 12px 0; }
.nav nav a[aria-current] { font-weight: 600; }
.localnav {
  position: sticky; top: 48px; z-index: 15;
  background: rgba(245, 245, 247, 0.86);
  backdrop-filter: saturate(180%) blur(20px);
  border-bottom: 1px solid rgba(0, 0, 0, 0.08);
}
.localnav-inner { max-width: 1060px; margin: 0 auto; padding: 0 22px; height: 52px; display: flex; align-items: center; gap: 24px; }
.localnav-title { font-size: 19px; font-weight: 600; letter-spacing: -0.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; flex: 0 1 auto; }
.localnav-links { display: flex; gap: 18px; overflow-x: auto; scrollbar-width: none; margin-left: auto; flex: 0 1 auto; }
.localnav-links::-webkit-scrollbar { display: none; }
.localnav-links a { color: #1d1d1f; font-size: 13px; white-space: nowrap; text-decoration: none; padding: 14px 0; }
.localnav-links a:hover { color: #0066cc; }
main { max-width: 1060px; margin: 0 auto; padding: 48px 22px 80px; }
main.wide { max-width: 1440px; }
h1 { font-size: 48px; line-height: 1.08; font-weight: 600; letter-spacing: -0.03em; margin: 0 0 8px; overflow-wrap: anywhere; }
h2 { font-size: 28px; line-height: 1.14; font-weight: 600; letter-spacing: -0.02em; margin: 0 0 16px; border: 0; padding: 0; }
h3 { font-size: 21px; font-weight: 600; letter-spacing: -0.015em; margin: 28px 0 8px; }
h4 { font-size: 17px; font-weight: 600; margin: 20px 0 6px; }
p { margin: 0.4rem 0 0.8rem; }
a { color: #0066cc; }
.eyebrow { margin: 0 0 6px; color: #6e6e73; font-size: 14px; }
.lede { margin: 0 0 28px; max-width: 34rem; color: #6e6e73; font-size: 21px; line-height: 1.38; letter-spacing: -0.016em; }
.muted { color: #6e6e73; }
.panel { background: #fff; border-radius: 18px; padding: 28px 28px 22px; margin: 18px 0; overflow-x: auto; }
.case-hero { margin-bottom: 8px; }
.panel:target { box-shadow: 0 0 0 3px rgba(0, 113, 227, 0.35); }
.facts { display: grid; grid-template-columns: repeat(auto-fill, minmax(12rem, 1fr)); gap: 14px 24px; margin: 18px 0 0; }
.facts p { margin: 0; overflow-wrap: anywhere; }
.facts .label { display: block; color: #6e6e73; font-size: 12px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; }
.badge { display: inline-block; padding: 2px 10px; border-radius: 980px; font-size: 13px; font-weight: 600; letter-spacing: 0.01em;
  background: #e8e8ed; color: #1d1d1f; white-space: nowrap; vertical-align: baseline; }
.badge.good { background: #e3f3e7; color: #1b6630; }
.badge.warn { background: #fdf0e1; color: #8f3a00; }
.badge.bad { background: #fde7e9; color: #a8001a; }
#dashboard { display: grid; grid-template-columns: repeat(auto-fill, minmax(132px, 1fr)); gap: 12px; margin: 8px 0 28px; }
.tile { background: #fff; border-radius: 18px; padding: 18px 20px 16px; }
.tile-number { display: block; font-size: 40px; line-height: 1; font-weight: 600; letter-spacing: -0.03em; }
.tile span:last-child { display: block; margin-top: 6px; color: #6e6e73; font-size: 14px; }
button { font-family: inherit; }
button {
  appearance: none; border: 0; cursor: pointer;
  background: #0071e3; color: #fff; border-radius: 980px;
  padding: 10px 20px; font-size: 15px; line-height: 1.2;
}
button:hover { background: #0077ed; }
button:focus-visible, a:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible {
  outline: 3px solid rgba(0, 113, 227, 0.45); outline-offset: 2px;
}
input, select, textarea {
  font: inherit; color: #1d1d1f; background: #fff;
  border: 1px solid #d2d2d7; border-radius: 12px; padding: 8px 12px; max-width: 100%;
}
input[type=file] { padding: 6px; }
input[type=radio] { accent-color: #0071e3; }
textarea { width: 100%; max-width: 40rem; min-height: 6rem; }
label { font-size: 15px; }
form { margin: 0 0 12px; }
#manual-inputs label, #decision-form label, #case-details label {
  display: grid; grid-template-columns: minmax(10rem, 16rem) 1fr; gap: 12px; align-items: center;
  margin: 0; padding: 10px 0; border-bottom: 1px solid #f0f0f2;
}
#manual-inputs > p, #manual-inputs > button, #case-details > button, #decision-form > button { margin-top: 14px; }
#decision-form textarea { grid-column: 2; }
.upload { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.upload label { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.field-error { color: #b23c00; font-size: 13px; }
.notice { background: #fdf0e1; color: #1d1d1f; border-radius: 12px; padding: 10px 14px; }
#analysis-policy::before { content: "Policy type: "; color: #6e6e73; }
#documents { list-style: none; margin: 0 0 18px; padding: 0; }
#documents li { display: grid; grid-template-columns: minmax(0, 1fr) auto auto auto; gap: 16px; align-items: baseline; padding: 14px 0; border-bottom: 1px solid #d2d2d7; }
.document-id, .file-reference { display: none; }
.filename { font-weight: 600; overflow-wrap: anywhere; }
.document-type, .uploaded-at, .document-status { color: #6e6e73; font-size: 13px; }
table { width: 100%; border-collapse: collapse; margin: 8px 0 4px; }
#cases { font-size: 14px; }
#cases th, #cases td { padding: 12px 6px; }
#cases .badge { font-size: 12px; padding: 2px 8px; }
#cases .date { white-space: nowrap; }
#error-message::first-letter { text-transform: uppercase; }
#cases td:first-child, #cases td.number { white-space: nowrap; }
#cases a, #summary-json, #report-link, a.back { display: inline-block; padding: 4px 0; }
td.number { text-align: right; font-variant-numeric: tabular-nums; }
th, td { border: 0; border-bottom: 1px solid #d2d2d7; padding: 14px 10px; text-align: left; vertical-align: top; }
th { color: #6e6e73; font-size: 12px; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; }
article { border: 0; border-bottom: 1px solid #d2d2d7; border-radius: 0; margin: 0; padding: 16px 0; }
blockquote { margin: 8px 0; padding-left: 14px; border-left: 2px solid #d2d2d7; color: #1d1d1f; overflow-wrap: anywhere; }
details { margin-top: 12px; }
summary { cursor: pointer; color: #0066cc; }
@media (max-width: 720px) {
  html { scroll-padding-top: 108px; }
  h1 { font-size: 34px; }
  h2 { font-size: 24px; }
  main { padding: 28px 16px 64px; }
  .panel { padding: 20px 16px 16px; border-radius: 14px; }
  .localnav-inner { padding: 0 16px; height: 44px; }
  .localnav-title { display: none; }
  .localnav-links { margin-left: 0; }
  #manual-inputs label, #decision-form label, #case-details label { grid-template-columns: 1fr; gap: 4px; }
  #decision-form textarea { grid-column: 1; }
  #documents li { grid-template-columns: 1fr; gap: 2px; }
  input, select { width: 100%; }
  input[type=radio] { width: auto; }
  th, td { padding: 10px 8px; }
}
@media print {
  .nav, .localnav, form, .no-print { display: none !important; }
  html, body { background: #fff; }
  main { max-width: none; padding: 0; }
  .panel { padding: 0; margin: 16px 0; overflow: visible; }
}
</style>"""
