"""Generate CAR/EAR executive overview PowerPoint (3 slides)."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

OUT_PATH = "/workspace/CAR_EAR_Underwriting_Executive_Overview.pptx"
PDF_PATH = "/workspace/CAR_EAR_Underwriting_Executive_Overview.pdf"

NAVY = RGBColor(0x1B, 0x2A, 0x4A)
TEAL = RGBColor(0x3D, 0x7A, 0x7A)
GREY_BG = RGBColor(0xF0, 0xF2, 0xF4)
GREY_LINE = RGBColor(0xC5, 0xCB, 0xD3)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
AMBER = RGBColor(0xC9, 0x8A, 0x1A)
BODY = RGBColor(0x2C, 0x33, 0x40)
MUTED = RGBColor(0x5A, 0x64, 0x72)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)


def set_slide_size(prs: Presentation) -> None:
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H


def add_title_bar(slide, title: str, subtitle: str | None = None) -> float:
    """Return y position below header."""
    bar = slide.shapes.add_shape(
        MSO_AUTO_SHAPE_TYPE.RECTANGLE, Inches(0), Inches(0), SLIDE_W, Inches(1.05)
    )
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()
    tf = bar.text_frame
    tf.clear()
    tf.margin_left = Inches(0.45)
    tf.margin_top = Inches(0.12)
    p = tf.paragraphs[0]
    p.text = title
    p.font.size = Pt(22)
    p.font.bold = True
    p.font.color.rgb = WHITE
    if subtitle:
        p2 = tf.add_paragraph()
        p2.text = subtitle
        p2.font.size = Pt(11)
        p2.font.color.rgb = RGBColor(0xB8, 0xD4, 0xD4)
        p2.space_before = Pt(2)
    return 1.15


def text_box(
    slide,
    left,
    top,
    width,
    height,
    lines: list[tuple[str, int, bool, RGBColor | None]],
    valign=MSO_ANCHOR.TOP,
):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.08)
    tf.margin_right = Inches(0.08)
    tf.margin_top = Inches(0.06)
    tf.margin_bottom = Inches(0.06)
    for i, (text, size, bold, color) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = text
        p.font.size = Pt(size)
        p.font.bold = bold
        p.font.color.rgb = color or BODY
        p.space_after = Pt(3)
    return box


def rounded_box(slide, left, top, width, height, fill, line=GREY_LINE):
    sh = slide.shapes.add_shape(
        MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE, left, top, width, height
    )
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.color.rgb = line
    sh.line.width = Pt(0.75)
    return sh


def add_arrow_right(slide, x, y, length=Inches(0.35)):
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, x, y, x + length, y
    )
    line.line.color.rgb = TEAL
    line.line.width = Pt(2)
    return line


def slide1(prs: Presentation) -> None:
    layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(layout)
    y0 = add_title_bar(
        slide,
        "How the CAR/EAR Underwriting Workbench Operates",
        "A connected workflow that transforms submission documents into a structured, evidence-backed underwriting review.",
    )

    stages = [
        (
            "1",
            "Submission\nIntake",
            "Underwriter opens a case and selects CAR or EAR. Upload PDF, DOCX, or XLSX with a document type "
            "(RFQ, proposal, BOQ, schedule, contract, equipment list, engineering or risk inspection). "
            "Legacy DOC is stored; parsing is not applied.",
            True,
        ),
        (
            "2",
            "Document\nIntelligence",
            "Parser-based reading (no language model): classify documents, extract project facts, and attach "
            "evidence (document, page or sheet, cell, excerpt). Surface parsing failures and type mismatches.",
            True,
        ),
        (
            "3",
            "Structured Risk\n& Validation",
            "Merge extractions into one Structured Risk record with explicit field status "
            "(extracted, not provided, unknown, conflict, needs review). Contract value and sum insured stay separate.",
            True,
        ),
        (
            "4",
            "Deterministic\nEngines",
            "Policy-specific CAR/EAR tariff rules grounded in supplied master tariff texts. Only verified "
            "provisions calculate; each rule shows inputs, formula, and source excerpt. "
            "Evaluation is SUCCESS, PARTIAL, or MISSING_INPUT — never an accept/decline decision.",
            True,
        ),
        (
            "5",
            "AI Underwriting\nCouncil",
            "Planned: five specialist agents plus an Underwriting Chair analyse the same case, cross-check "
            "evidence and rule outputs, and highlight disagreements and open questions.",
            False,
        ),
        (
            "6",
            "Underwriter\nWorkbench\n& Action",
            "Today: a case review view combines structured risk, issues lists, and tariff results. "
            "Target: full review pack, clarification workflow, specialist referral, and recorded rationale. "
            "Authorised underwriter decides.",
            False,
        ),
    ]

    box_w = Inches(3.95)
    box_h = Inches(1.55)
    h_gap = Inches(0.22)
    v_gap = Inches(0.28)
    start_x = Inches(0.35)
    row_tops = (Inches(y0 + 0.12), Inches(y0 + 0.12) + box_h + v_gap)

    planned_fill = RGBColor(0xFF, 0xF8, 0xEC)

    for i, (num, head, body, built) in enumerate(stages):
        row, col = divmod(i, 3)
        x = start_x + col * (box_w + h_gap)
        row_top = row_tops[row]
        arrow_y = row_top + Inches(0.78)
        if col < 2:
            add_arrow_right(slide, x + box_w + Inches(0.04), arrow_y, Inches(0.16))
        elif row == 0:
            cx = x + box_w / 2
            line = slide.shapes.add_connector(
                MSO_CONNECTOR.STRAIGHT,
                cx,
                row_top + box_h,
                cx,
                row_tops[1] - Inches(0.04),
            )
            line.line.color.rgb = TEAL
            line.line.width = Pt(2)

        container = rounded_box(
            slide, x, row_top, box_w, box_h, WHITE if built else planned_fill
        )
        tf = container.text_frame
        tf.clear()
        tf.margin_left = Inches(0.1)
        tf.margin_right = Inches(0.08)
        tf.margin_top = Inches(0.08)

        badge = slide.shapes.add_shape(
            MSO_AUTO_SHAPE_TYPE.OVAL, x + Inches(0.08), row_top + Inches(0.08), Inches(0.32), Inches(0.32)
        )
        badge.fill.solid()
        badge.fill.fore_color.rgb = TEAL
        badge.line.fill.background()
        btf = badge.text_frame
        btf.text = num
        btf.paragraphs[0].alignment = PP_ALIGN.CENTER
        btf.paragraphs[0].font.size = Pt(11)
        btf.paragraphs[0].font.bold = True
        btf.paragraphs[0].font.color.rgb = WHITE
        btf.vertical_anchor = MSO_ANCHOR.MIDDLE

        p = tf.paragraphs[0]
        p.text = head
        p.font.size = Pt(10.5)
        p.font.bold = True
        p.font.color.rgb = NAVY
        p.space_before = Pt(22)

        p2 = tf.add_paragraph()
        p2.text = body
        p2.font.size = Pt(7.5)
        p2.font.color.rgb = BODY
        p2.line_spacing = 1.05
        if not built:
            p3 = tf.add_paragraph()
            p3.text = "Target capability"
            p3.font.size = Pt(7)
            p3.font.bold = True
            p3.font.color.rgb = AMBER

    note = rounded_box(
        slide, Inches(0.35), Inches(4.35), Inches(12.6), Inches(0.48), GREY_BG
    )
    ntf = note.text_frame
    ntf.clear()
    p = ntf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.text = (
        "Structured facts → deterministic rules → selective AI analysis → human underwriting judgement"
    )
    p.font.size = Pt(11)
    p.font.bold = True
    p.font.color.rgb = NAVY

    text_box(
        slide,
        Inches(0.35),
        Inches(4.92),
        Inches(12.6),
        Inches(0.85),
        [
            (
                "Repository today: evidence-backed case workflow from document upload through Structured Risk "
                "and deterministic tariff evaluation against master CAR/EAR tariff sources. "
                "Not yet built: exposure engine, add-on engine, automatic policy classification, "
                "referral workflow, and AI agents.",
                7.5,
                False,
                MUTED,
            ),
            (
                "Principle: supplied tariff documents are authoritative — rates, excesses, and limits are not invented.",
                7.5,
                True,
                NAVY,
            ),
        ],
    )


def slide2(prs: Presentation) -> None:
    layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(layout)
    y0 = add_title_bar(slide, "How the Systems and AI Agents Work Together")

    layer_a_top = Inches(y0 + 0.05)
    layer_label = text_box(
        slide,
        Inches(0.35),
        layer_a_top,
        Inches(2.2),
        Inches(0.35),
        [("Layer A — Core systems", 11, True, TEAL)],
    )

    systems = [
        (
            "A",
            "Case & Document\nManagement",
            "Unique case ID, CAR/EAR policy, typed uploads, files under data/",
            "Built",
        ),
        (
            "B",
            "Document\nIntelligence",
            "Parsers for PDF/XLSX/DOCX; classification; Structured Risk + evidence",
            "Built",
        ),
        (
            "C",
            "Risk Validation\n& Classification",
            "Missing, conflict, and needs-review lists; manual CAR/EAR today",
            "Partial",
        ),
        (
            "D",
            "Deterministic\nRule Engines",
            "Separate CAR & EAR rule sets; verified clauses only; no LLM",
            "Built",
        ),
        (
            "E",
            "Evidence & Workflow\nOrchestration",
            "Case store links documents, analysis, tariff; agents/referrals planned",
            "Emerging",
        ),
        (
            "F",
            "Underwriter\nWorkbench",
            "Local review UI: analyse documents, run tariff, inspect outputs",
            "Partial",
        ),
    ]

    sy = layer_a_top + Inches(0.38)
    sw = Inches(1.95)
    sh = Inches(1.28)
    sx = Inches(0.35)
    sg = Inches(0.08)
    status_color = {"Built": TEAL, "Partial": AMBER, "Emerging": MUTED}

    for i, (letter, name, out, maturity) in enumerate(systems):
        x = sx + i * (sw + sg)
        fill = WHITE if maturity == "Built" else RGBColor(0xFF, 0xF8, 0xEC)
        box = rounded_box(slide, x, sy, sw, sh, fill)
        tf = box.text_frame
        tf.clear()
        tf.margin_left = Inches(0.06)
        p = tf.paragraphs[0]
        p.text = f"{letter}. {name.replace(chr(10), ' ')}"
        p.font.size = Pt(7.5)
        p.font.bold = True
        p.font.color.rgb = NAVY
        p2 = tf.add_paragraph()
        p2.text = f"→ {out}"
        p2.font.size = Pt(6.5)
        p2.font.color.rgb = BODY
        p3 = tf.add_paragraph()
        p3.text = maturity
        p3.font.size = Pt(6.5)
        p3.font.bold = True
        p3.font.color.rgb = status_color.get(maturity, MUTED)
        if i < 5:
            add_arrow_right(slide, x + sw + Inches(0.01), sy + Inches(0.55), Inches(0.06))

    chain_note = rounded_box(slide, Inches(0.35), Inches(2.72), Inches(12.6), Inches(0.5), GREY_BG)
    ctf = chain_note.text_frame
    ctf.clear()
    p = ctf.paragraphs[0]
    p.text = (
        "Evidence and case state stay on one case: re-running analysis or tariff refreshes linked outputs; "
        "new uploads clear prior tariff until re-evaluated. Layer B agents are design targets — not in the repo yet."
    )
    ctf.paragraphs[0].font.size = Pt(9)
    ctf.paragraphs[0].font.color.rgb = NAVY
    ctf.paragraphs[0].alignment = PP_ALIGN.CENTER

    layer_b_top = Inches(3.42)
    text_box(
        slide,
        Inches(0.35),
        layer_b_top,
        Inches(5.5),
        Inches(0.35),
        [("Layer B — Specialist AI agents (target; uses LLM interpretation, not tariff math)", 10, True, TEAL)],
    )

    agents = [
        (
            "Submission Analyst",
            "Summarise submission; missing fields, contradictions, document gaps; evidence-backed findings.",
        ),
        (
            "Engineering Analyst",
            "Construction/erection, site, equipment, testing signals; technical questions — no invented facts.",
        ),
        (
            "Tariff Analyst",
            "Tariff provisions and conditions; explains inputs and rule applicability using engine outputs.",
        ),
        (
            "Coverage Analyst",
            "Covers, extensions, limits, excesses, gaps; clarification needs — no unauthorised cover promises.",
        ),
        (
            "Underwriting Chair",
            "Cross-check evidence and rules; consolidate review; conflicts, gaps, referrals, next actions.",
        ),
    ]

    ay = layer_b_top + Inches(0.38)
    aw = Inches(2.42)
    ah = Inches(1.05)
    ax = Inches(0.35)
    ag = Inches(0.05)
    for i, (title, desc) in enumerate(agents):
        x = ax + i * (aw + ag)
        box = rounded_box(slide, x, ay, aw, ah, RGBColor(0xF7, 0xFA, 0xFA))
        tf = box.text_frame
        tf.clear()
        tf.margin_left = Inches(0.06)
        p = tf.paragraphs[0]
        p.text = title
        p.font.size = Pt(8)
        p.font.bold = True
        p.font.color.rgb = NAVY
        p2 = tf.add_paragraph()
        p2.text = desc
        p2.font.size = Pt(6.5)
        p2.font.color.rgb = BODY

    flow_top = Inches(4.55)
    flow_steps = [
        "Shared Case Context",
        "Parallel Specialist Analysis",
        "Evidence & Rule Cross-Checks",
        "Chair Consolidation",
        "Underwriter Review",
    ]
    fw = Inches(2.35)
    fx = Inches(0.35)
    for i, step in enumerate(flow_steps):
        x = fx + i * (fw + Inches(0.12))
        if i < len(flow_steps) - 1:
            add_arrow_right(slide, x + fw + Inches(0.02), flow_top + Inches(0.22), Inches(0.1))
        box = rounded_box(slide, x, flow_top, fw, Inches(0.48), TEAL if i == 4 else NAVY)
        tf = box.text_frame
        tf.text = step
        tf.paragraphs[0].font.size = Pt(7.5)
        tf.paragraphs[0].font.bold = True
        tf.paragraphs[0].font.color.rgb = WHITE
        tf.paragraphs[0].alignment = PP_ALIGN.CENTER
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE

    flows = rounded_box(slide, Inches(0.35), Inches(5.15), Inches(6.1), Inches(0.95), WHITE)
    ftf = flows.text_frame
    ftf.clear()
    p = ftf.paragraphs[0]
    p.text = "Information exchanged"
    p.font.size = Pt(8)
    p.font.bold = True
    p.font.color.rgb = NAVY
    for item in [
        "Structured risk facts",
        "Evidence references & excerpts",
        "Tariff / rule-engine outputs",
        "Specialist findings & uncertainty flags",
        "Consolidated issues & recommended actions",
    ]:
        bp = ftf.add_paragraph()
        bp.text = f"• {item}"
        bp.font.size = Pt(7)
        bp.font.color.rgb = BODY

    principle = rounded_box(slide, Inches(6.6), Inches(5.15), Inches(6.35), Inches(0.95), GREY_BG)
    ptf = principle.text_frame
    ptf.clear()
    p = ptf.paragraphs[0]
    p.text = "Division of responsibility"
    p.font.size = Pt(8)
    p.font.bold = True
    p.font.color.rgb = NAVY
    p2 = ptf.add_paragraph()
    p2.text = (
        "Rule engines calculate. AI agents interpret, analyse, and explain. "
        "The Underwriting Chair consolidates. The authorised underwriter decides."
    )
    p2.font.size = Pt(8)
    p2.font.color.rgb = BODY
    p3 = ptf.add_paragraph()
    p3.text = "Agents do not bind cover, approve risks, or override tariff calculations."
    p3.font.size = Pt(7)
    p3.font.color.rgb = AMBER


def slide3(prs: Presentation) -> None:
    layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(layout)
    y0 = add_title_bar(
        slide, "From AI-Assisted Analysis to an Underwriter-Ready Review"
    )

    col1_x = Inches(0.35)
    col_w = Inches(6.15)
    top = Inches(y0 + 0.1)

    text_box(
        slide,
        col1_x,
        top,
        col_w,
        Inches(0.3),
        [("A. Underwriting review pack", 11, True, TEAL)],
    )

    pack_items = [
        (
            "Structured Risk Profile",
            "Insured, principal, contractor, location, values, periods, testing, zones, requested covers "
            "(per-field status on case page today)",
        ),
        (
            "Evidence Register",
            "Document name, page, sheet, cell, section, supporting excerpt for extracted facts",
        ),
        (
            "Tariff Evaluation",
            "Per-rule outcomes from CAR/EAR engines: inputs, formula, rates, premiums where verified, "
            "excesses/limits/discounts; overall SUCCESS / PARTIAL / MISSING_INPUT",
        ),
        (
            "Parsing & Quality Issues",
            "Parsing failures, classification discrepancies, missing fields, conflicts, needs review "
            "(shown today before tariff can run on complete Structured Risk)",
        ),
        (
            "Risk & Coverage Findings",
            "Target: engineering and coverage analyst outputs on exposures and extensions",
        ),
        (
            "Agent Consolidation",
            "Target: Chair summary — aligned findings, conflicts, referral reasons",
        ),
        (
            "Next Actions",
            "Target workflow statuses: ready for review, clarification required, specialist referral",
        ),
    ]

    table_shape = slide.shapes.add_table(
        len(pack_items) + 1, 2, col1_x, top + Inches(0.32), col_w, Inches(2.35)
    )
    table = table_shape.table
    table.columns[0].width = Inches(2.1)
    table.columns[1].width = Inches(4.05)
    hdr = table.cell(0, 0)
    hdr.text = "Component"
    table.cell(0, 1).text = "Content"
    for c in range(2):
        cell = table.cell(0, c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        for p in cell.text_frame.paragraphs:
            p.font.size = Pt(8)
            p.font.bold = True
            p.font.color.rgb = WHITE
    for ri, (comp, content) in enumerate(pack_items, start=1):
        table.cell(ri, 0).text = comp
        table.cell(ri, 1).text = content
        for c in range(2):
            cell = table.cell(ri, c)
            for p in cell.text_frame.paragraphs:
                p.font.size = Pt(7)
                p.font.color.rgb = BODY
            if ri % 2 == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = GREY_BG

    col2_x = Inches(6.65)
    text_box(
        slide,
        col2_x,
        top,
        col_w,
        Inches(0.3),
        [("B. Workflow outcomes (statuses, not auto decisions)", 11, True, TEAL)],
    )

    outcomes = [
        (
            "Ready for Underwriter Review",
            "Sufficient information; results and evidence accessible for the next review stage.",
            WHITE,
        ),
        (
            "Clarification Required",
            "Missing, conflicting, or uncertain facts; specific follow-up questions identified.",
            RGBColor(0xFF, 0xF8, 0xE8),
        ),
        (
            "Specialist Referral",
            "Complex exposure, unusual conditions, rule interpretation, or authority limits.",
            RGBColor(0xFF, 0xF8, 0xE8),
        ),
    ]
    oy = top + Inches(0.32)
    for i, (title, desc, fill) in enumerate(outcomes):
        box = rounded_box(slide, col2_x, oy + i * Inches(0.78), col_w, Inches(0.72), fill)
        tf = box.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = f"{i + 1}. {title}"
        p.font.size = Pt(8.5)
        p.font.bold = True
        p.font.color.rgb = NAVY if i == 0 else AMBER if i > 0 else NAVY
        if i > 0:
            p.font.color.rgb = NAVY
        p2 = tf.add_paragraph()
        p2.text = desc
        p2.font.size = Pt(7)
        p2.font.color.rgb = BODY

    gov_top = Inches(4.05)
    text_box(
        slide,
        col1_x,
        gov_top,
        Inches(12.6),
        Inches(0.28),
        [("C. Governance and control principles", 11, True, TEAL)],
    )
    principles = [
        "Source traceability for facts (evidence objects) and tariff clauses (text excerpts)",
        "Deterministic tariff engine — no LLM in premium calculation",
        "Explicit NOT_PROVIDED, UNKNOWN, CONFLICT, NEEDS_REVIEW — no silent fill-ins",
        "Unsupported tariff tables/rates marked SOURCE_UNCLEAR or NOT_IMPLEMENTED",
        "Workbench does not accept, decline, or bind cover",
        "Reviewable outputs per case (target: persistent history beyond current session)",
        "Submission files stored with case; confidentiality per organisational policy",
    ]
    px = col1_x
    py = gov_top + Inches(0.3)
    pw = Inches(6.0)
    for i, pr in enumerate(principles):
        col = i % 2
        row = i // 2
        box = rounded_box(
            slide,
            px + col * Inches(6.3),
            py + row * Inches(0.38),
            pw,
            Inches(0.34),
            GREY_BG,
        )
        box.text_frame.text = f"• {pr}"
        box.text_frame.paragraphs[0].font.size = Pt(7)
        box.text_frame.paragraphs[0].font.color.rgb = BODY

    val_top = Inches(5.55)
    text_box(
        slide,
        col1_x,
        val_top,
        Inches(12.6),
        Inches(0.28),
        [("D. Business value", 11, True, TEAL)],
    )
    values = (
        "Less manual hunting through RFQs, BOQs, and schedules • Consistent handling of verified India CAR/EAR "
        "tariff clauses already encoded in the workbench • Earlier visibility of missing sum insured, zones, "
        "and civil-works splits • Clear hand-off when premium is PARTIAL or inputs are missing • "
        "Explainable rule-by-rule tariff output for audit • Platform to add exposure, add-ons, and AI council "
        "without replacing deterministic pricing"
    )
    vbox = rounded_box(slide, col1_x, val_top + Inches(0.3), Inches(12.6), Inches(0.55), WHITE)
    vtf = vbox.text_frame
    vtf.text = values
    vtf.paragraphs[0].font.size = Pt(8)
    vtf.paragraphs[0].font.color.rgb = BODY

    closing = rounded_box(slide, col1_x, Inches(6.45), Inches(12.6), Inches(0.55), NAVY)
    ctf = closing.text_frame
    ctf.clear()
    p = ctf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    p.text = (
        "The objective is not to automate underwriting judgement away. It is to give underwriters a more "
        "complete, consistent, explainable, and actionable view of each risk."
    )
    p.font.size = Pt(9)
    p.font.bold = True
    p.font.color.rgb = WHITE


def export_pdf() -> None:
    import shutil
    import subprocess

    if not shutil.which("libreoffice"):
        print(f"Skipped PDF (install libreoffice-impress to produce {PDF_PATH})")
        return
    subprocess.run(
        [
            "libreoffice",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(Path(OUT_PATH).parent),
            OUT_PATH,
        ],
        check=True,
    )
    print(f"Wrote {PDF_PATH}")


def main() -> None:
    from pathlib import Path

    prs = Presentation()
    set_slide_size(prs)
    slide1(prs)
    slide2(prs)
    slide3(prs)
    prs.save(OUT_PATH)
    print(f"Wrote {OUT_PATH} with {len(prs.slides)} slides")
    export_pdf()


if __name__ == "__main__":
    main()
