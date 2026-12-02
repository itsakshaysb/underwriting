# UX and UI requirements

For anyone changing how the workbench looks, including Cursor. Read `AGENTS.md` and `HANDOVER.md` first; this file covers only the pages.

Last updated: 23 November 2026.

## 1. Who uses it and what for

An underwriter opens one case for each CAR or EAR submission, uploads the documents, reads what the application found in them, enters what is missing, runs the tariff, and records a decision. The application never decides. The pages must make clear, at every step, which values came from a document, which a person entered, which the code worked out, and what is still unknown.

It is also a demonstration project for the owner's CV. A visitor will run `python3 scripts/seed_demo.py`, open the dashboard, click a case, and read the report. Those three screens matter most.

**Desktop only.** The pages are for a laptop or desktop screen, 1280px wide and up. Phones are not a target (the owner's decision, 23 November 2026), so no time should go on phone layouts. The few phone rules already in `STYLE` may stay or go.

## 2. Where the pages are made

| File | What it holds |
| --- | --- |
| `underwriting/ui.py` | The one style sheet (`STYLE`), the page shell `page()`, the top bar, the case section bar `local_nav()`, status badges `badge()`, `indian_amount()`, `short_name()` |
| `underwriting/app.py` | The pages: `home_page`, `case_page`, `report_page`, `error_page`, and the forms on the case page |
| `underwriting/chair/report.py` | The underwriting summary block |
| `underwriting/document_intelligence/report.py` | The document analysis block |
| `underwriting/tariff_engine/report.py` | The tariff evaluation block |

Every page goes through `ui.page(title, body, current="", subnav="", wide=False)`. Do not write a second `<html>` or `<head>` anywhere.

## 3. Rules that must not be broken

1. **No JavaScript.** The content security policy is `script-src 'none'`. Every interaction is a link, a form post, or CSS (`:target`, `<details>`). The tests check the header.
2. **No outside resources.** The policy allows only `'self'` and inline styles: no web fonts, CDN style sheets, CSS frameworks, or icon fonts. Use the system font stack already in `STYLE`.
3. **Keep every element id and its text together.** The tests read the HTML. A badge is `<span class="badge warn" id="case-status">REFERRED</span>`. The class comes before the id, so `id="case-status">REFERRED</span>` stays in one piece. Use `ui.badge(value, element_id)` and it is done for you.
4. **Show recorded states as they are recorded.** `UNDERWRITING_REVIEW`, `REFERRAL_TRIGGERS_PRESENT` and the rest are the values the tests and the JSON use. You may add a plain-words label beside a code; do not replace the code.
5. **Keep form field names, methods and actions.** Every form posts to the same site, and the server refuses a cross-site post.
6. **Keep the layers apart on screen.** A value read from a document shows its evidence (file, page, excerpt). A value a person entered is labelled as entered. A derived value (a zone from a pincode) says what it came from. A conflict shows both values and no chosen one. Never style an entered or derived value to look like a document fact.
7. **The decision is the underwriter's.** No pre-selected outcome, no "recommended" button, nothing that suggests the application accepts or declines.
8. **Language-model output is labelled as such**, sits in its own section (Council, Commentary, Values proposed from prose), and is never mixed into facts or premium lines.
9. **The sample company documents are fictional.** Wherever their content is shown, the "fictional" notice (`#company-sample-notice`) stays visible.
10. **The report prints cleanly.** In print, the top bar, the section bar, every form, and anything with `.no-print` are hidden.

## 4. What the tests look for

Change these only together with the test that reads them.

Element ids:
`analysis-policy`, `analysis-state`, `authority-level`, `case-id`, `case-status`, `chair-status`, `chair-summary`, `commentary-status`, `company-sample-notice`, `council-engineering`, `council-guidelines`, `council-sent`, `council-state`, `council-status`, `count-car`, `count-ear`, `count-referred`, `count-total`, `created-at`, `decision-outcome`, `decision-reviewer`, `decision-state`, `error-message`, `guidance-source`, `manual-inputs`, `missing-fields`, `parsing-failures`, `policy-type`, `premium-ear`, `premium-total`, `proposals-discarded`, `proposals-state`, `proposals-status`, `row-suggestions`, `rule-ear`, `structured-risk`, `summary-state`, `summary-status`, `tariff-completeness`, `tariff-manual`, `tariff-state`, `tariff-status`, `updated-at`, `zone-value`.

Exact strings, among others:

- Dashboard row: `<a href="/cases/{id}">{first 8}</a></td><td>CAR</td><td><span class="badge plain">DRAFT</span></td>`
- Dashboard cells: `<td>Station B</td>`, `<td>B. Reviewer</td>`, `<td>REFER_TO_HIGHER_AUTHORITY</td>` (the decision cell is plain text, not a badge)
- Report: `<h1>Underwriting report</h1>`, no `<form`, `<tr><th>Project</th><td>Station B</td></tr>`, `<h2>Language-model council</h2>` only when a council ran
- `created-at` and `updated-at` end in `+00:00`
- Empty states: `Analysis has not been run.`, `The underwriting summary has not been run.`, `Tariff evaluation has not been run.`, `Run the underwriting summary to record a decision.`
- Errors: `<p id="error-message">…</p>` and `<a class="back" href="…">`

Run `python3 -m pytest -q` after any change. All tests must pass.

## 5. The design in place

The look came from Cursor's restyle (light canvas, white panels, translucent bars, blue pill buttons). It is light only, by choice.

**Colours**

| Use | Value |
| --- | --- |
| Page background | `#f5f5f7` |
| Text | `#1d1d1f` |
| Secondary text | `#6e6e73` |
| Lines and input borders | `#d2d2d7` |
| Buttons | `#0071e3`, hover `#0077ed` |
| Links | `#0066cc` |
| Badge, good | `#e3f3e7` on `#1b6630` |
| Badge, warn | `#fdf0e1` on `#8f3a00` |
| Badge, bad | `#fde7e9` on `#a8001a` |
| Badge, plain | `#e8e8ed` on `#1d1d1f` |

Which state gets which tone is set in `ui.py` (`_GOOD`, `_WARN`, `_BAD`). Anything not listed is plain. Keep badge backgrounds solid: a translucent background breaks the contrast check.

**Type:** system font. h1 48px, h2 28px, h3 21px, body 17px, labels 15px, table headings 12px uppercase. Nothing smaller than 12px.

**Shape:** panels 18px radius, inputs 12px, buttons and badges fully rounded.

**Width:** content 1060px; the dashboard uses `wide=True` for 1440px, because its table has twelve columns. Below 1440px the table scrolls inside its panel; the page itself does not.

**Parts:**

| Class | What it is |
| --- | --- |
| `.nav`, `.mark` | Top bar, sticky |
| `.localnav` | Case section bar, sticky under the top bar; its links scroll sideways if the window is narrow |
| `.panel` | White section. Scrolls its own wide tables (`overflow-x: auto`), so the page never does |
| `.eyebrow`, `.lede` | Small line above an h1; larger grey line below it |
| `.case-hero`, `.facts`, `.label` | The case overview: name, then a grid of labelled facts |
| `.tile`, `.tile-number` | Dashboard counts |
| `.badge` + `good` / `warn` / `bad` / `plain` | Recorded states |
| `.notice` | A warning or the fictional-sample notice |
| `.muted` | Secondary text |
| `.no-print` | Hidden when printing |
| `td.number` | Right-aligned figures |

## 6. The pages

**Dashboard `/`**: eyebrow, h1, lede; count tiles; New case panel; Cases table.

**Case `/cases/{id}`**: the section bar with links to every section. Then:

- The overview: the policy badge and the case id, the h1 (project name, else the principal, else the insured), and the facts grid.
- One panel for each section, with ids `sec-details`, `sec-documents`, `sec-analysis`, `sec-proposals`, `sec-inputs`, `sec-summary`, `sec-council`, `sec-decision`, `sec-tariff`, `sec-history`.
- The panel a link points to is outlined (`.panel:target`). If you add a section, add its link.

**Report `/cases/{id}/report`**: read-only, no forms. A details table, then decision, summary, council (only if run), documents, facts, tariff rules, history. Meant to be printed to PDF.

**Error pages**: `error_page()` shows the status, the reason in `#error-message`, and a link back to the case if it exists, else to the cases.

## 7. Checks a change must pass

`node scripts/audit_pages.js` checks these on the dashboard, three cases, their reports and the not-found page, at 1440px and 1280px:

- the page never scrolls sideways
- `<html lang="en">`, a viewport meta, a title, and exactly one meaningful h1
- every input, select and textarea has a label
- every link and button is at least 24px tall
- text contrast at least 4.5:1 (3:1 for large text)
- no text under 12px
- no browser errors

To run it:

```bash
python3 scripts/seed_demo.py
```

```bash
python3 -m underwriting
```

```bash
node scripts/audit_pages.js http://127.0.0.1:8765 /tmp/shots
```

It needs Playwright for Node. It only reads pages.

Also by hand: keyboard focus is visible on every control; the report prints with no bars or forms (browser print preview).

## 8. What was wrong in the first restyle, and how it was fixed

Kept here so the same mistakes are not made again.

| Problem | Fix |
| --- | --- |
| Case page and report scrolled 466px sideways on a phone (tables, file input) | Panels scroll their own content; inputs `max-width: 100%`; documents list becomes one column under 720px |
| No `lang` on `<html>` | `page()` writes `lang="en"` |
| The case h1 was only "EAR" | h1 is the project name; the policy is a badge in the eyebrow |
| A 25,000px page with no way to move between sections | Sticky section bar |
| Nav text 12px; links under 24px tall | 13–14px text with padding to reach 24px |
| "EAR" alone on a line in the analysis block | `#analysis-policy::before` adds "Policy type:" |
| Twelve-column table ran off its panel | Wider dashboard, smaller table text, dates kept whole |
| Errors were bare text with no way back | Error pages with a back link |

The restyle was also made on an older copy of `app.py` that lacked the newer features, so the merge had to redo the pages by hand. **Start any restyle from the current branch, and change `ui.py` rather than the markup where you can.**

## 9. Worth doing next

In order of value. None of these changes a test unless noted.

1. **Shorter case page.** It is about 29,000px tall. Put the full tariff evaluation, the analysis evidence and the history in `<details>` blocks, closed by default. The content stays in the HTML, so the tests still find it.
2. **Plain words beside status codes.** For example, "Referral triggers present" under `REFERRAL_TRIGGERS_PRESENT` on the overview. Keep the code in its badge (rule 4).
3. **A step guide on the case page.** Upload → Analyze → Inputs → Run underwriting → Decide, with the current step marked. It can be worked out from the case status, without scripts.
4. **New case control.** The CAR/EAR radios are small; style the labels as a two-part segmented control (CSS only, the radio stays for the form).
5. **Friendlier times** beside the ISO ones, for example "23 Nov 2026, 10:02 UTC". The `created-at` and `updated-at` spans must still end in `+00:00`, or the test changes with them.
6. **Upload hints.** Say which file types are accepted (PDF, DOC, DOCX, XLSX) and the size limit, next to the file field.
7. **Dark mode**, only if wanted. Every badge pair must pass the contrast check again.
