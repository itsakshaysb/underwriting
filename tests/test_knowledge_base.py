"""Retrieval over the tariffs and a company's documents, and the company's hard limits."""

import json
from decimal import Decimal
from pathlib import Path

from test_underwriting import ear_case
from underwriting.knowledge_base.company_rules import check_company_rules
from underwriting.knowledge_base.corpus import SAMPLE_DIR, company_dir, corpus, load_company
from underwriting.knowledge_base.retriever import Index, words
from underwriting.models import DocumentType, PolicyType
from underwriting.store import CaseStore
from underwriting.tariff_engine.decimals import CRORE
from underwriting.tariff_engine.models import EvaluationInputs, MoneyAmount

COMPANY = ("GUIDELINE", "TREATY", "AUTHORITY")


def crore(number: str) -> MoneyAmount:
    return MoneyAmount(Decimal(number) * CRORE, "INR")


def test_sample_documents_split_into_clauses_with_their_scope_and_labels():
    clauses = {clause.clause_id: clause for clause in load_company(SAMPLE_DIR)}
    assert len(clauses) >= 25
    assert all(clause.fictional for clause in clauses.values())
    testing = clauses["UWG-4.1"]
    assert testing.policy == "EAR"
    assert testing.kind == "GUIDELINE"
    assert testing.confidential is False
    assert testing.section.endswith("4 Erection risks > 4.1 Testing period")
    assert "longer than 3 months" in testing.text
    assert clauses["UWG-5.2"].policy == "CAR"
    assert clauses["UWG-3.1"].policy == "BOTH"
    assert clauses["TRY-2.1"].confidential is True
    assert clauses["TRY-2.1"].kind == "TREATY"
    assert clauses["AUT-1.1"].kind == "AUTHORITY"
    # The introduction under the title is a notice, not a clause.
    assert not any("fictional sample written for demonstration" in clause.text for clause in clauses.values())


def test_every_company_rule_points_at_a_clause_that_exists():
    clauses = {clause.clause_id for clause in load_company(SAMPLE_DIR)}
    rules = json.loads((SAMPLE_DIR / "company_rules.json").read_text(encoding="utf-8"))
    cited = [rules["treaty_capacity"]["clause_id"], rules["treaty_period"]["clause_id"], rules["third_party_limit"]["clause_id"]]
    cited += [step["clause_id"] for step in rules["authority"]]
    cited += [row["clause_id"] for rows in rules["schedule_rows"].values() for row in rows]
    cited += [rules["testing_period"]["clause_id"], rules["escalation"]["clause_id"]]
    assert set(cited) <= clauses
    assert rules["fictional"] is True


def test_retrieval_ranks_the_clause_about_the_topic_first_and_keeps_to_the_policy():
    index = Index(corpus())
    ear = index.search("testing period commissioning hot testing", "EAR", COMPANY, 3)
    assert ear[0].clause.clause_id == "UWG-4.1"
    car = index.search("testing period commissioning hot testing", "CAR", COMPANY, 3)
    assert all(hit.clause.policy in ("CAR", "BOTH") for hit in car)
    assert "UWG-4.1" not in [hit.clause.clause_id for hit in car]
    capacity = index.search("authority sum insured treaty capacity", "EAR", COMPANY, 3)
    assert {hit.clause.clause_id for hit in capacity[:2]} == {"AUT-1.3", "TRY-2.1"}
    tariff = index.search("earthquake zone", "CAR", ("TARIFF",), 2)
    assert tariff and all(hit.clause.kind == "TARIFF" and hit.clause.policy == "CAR" for hit in tariff)
    assert tariff[0].clause.page is not None
    again = index.search("testing period commissioning hot testing", "EAR", COMPANY, 3)
    assert [(hit.clause.clause_id, hit.score) for hit in again] == [(hit.clause.clause_id, hit.score) for hit in ear]


def test_one_shared_word_out_of_several_is_not_a_match():
    index = Index(corpus())
    hits = index.search("testing period commissioning hot testing", "CAR", COMPANY, 5)
    assert all(len(hit.matched) >= 2 for hit in hits)
    assert index.search("zzzz qqqq", "CAR", COMPANY, 5) == []
    assert words("The Policies of the Insured") == ["policy", "insured"]


def test_company_folder_can_be_switched_off_or_pointed_elsewhere(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("UNDERWRITING_COMPANY_KNOWLEDGE", "none")
    assert company_dir() is None
    assert all(clause.kind == "TARIFF" for clause in corpus())
    assert check_company_rules("CAR", EvaluationInputs(sum_insured=crore("10"))) is None
    own = tmp_path / "ours"
    own.mkdir()
    (own / "appetite.md").write_text(
        "---\ntitle: Our appetite\nkind: GUIDELINE\nprefix: OUR\nconfidential: yes\n---\n\n"
        "# Our appetite\n\n## 1. Roads\n\n### 1.1 Hill roads\nRoads in hilly or ghat areas are referred.\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("UNDERWRITING_COMPANY_KNOWLEDGE", str(own))
    company = [clause for clause in corpus() if clause.kind != "TARIFF"]
    assert [clause.clause_id for clause in company] == ["OUR-1.1"]
    assert company[0].confidential is True and company[0].fictional is False
    assert company[0].source == "appetite.md"
    assert check_company_rules("CAR", EvaluationInputs(sum_insured=crore("10"))) is None
    monkeypatch.delenv("UNDERWRITING_COMPANY_KNOWLEDGE")
    assert company_dir() == SAMPLE_DIR


def test_authority_level_follows_the_sum_insured_exactly():
    def level(amount: str):
        return check_company_rules("CAR", EvaluationInputs(sum_insured=crore(amount))).authority_level

    # Underwriter up to Rs 50 crore, Senior Underwriter up to Rs 200 crore, Head up to Rs 500 crore.
    assert level("50") == "Underwriter"
    assert level("50.01") == "Senior Underwriter"
    assert level("200") == "Senior Underwriter"
    assert level("500") == "Head of Engineering Underwriting"
    above = check_company_rules("CAR", EvaluationInputs(sum_insured=crore("501")))
    assert above.authority_level is None
    codes = {finding.code: finding for finding in above.findings}
    assert codes["ABOVE_EVERY_AUTHORITY"].refers is True
    assert codes["ABOVE_TREATY_CAPACITY"].clause_id == "TRY-2.1"
    unknown = check_company_rules("CAR", EvaluationInputs())
    assert unknown.authority_level is None and unknown.findings == ()
    assert unknown.fictional is True


def test_treaty_limits_and_referred_risks_become_findings_with_their_clause():
    car = check_company_rules(
        "CAR",
        EvaluationInputs(
            sum_insured=crore("20"),
            tariff_risk_code="CAR-059",
            duration_count=49,
            duration_unit="month",
            requested_tpl=crore("11"),
            escalation_percent=Decimal("25"),
        ),
    )
    codes = {finding.code: finding for finding in car.findings}
    assert codes["RISK_EXCLUDED_FROM_TREATY"].clause_id == "TRY-3.1"
    assert codes["PERIOD_ABOVE_TREATY"].clause_id == "TRY-1.2"
    assert codes["THIRD_PARTY_ABOVE_TREATY"].clause_id == "TRY-2.2"
    assert codes["ESCALATION_TO_BE_REFERRED"].clause_id == "UWG-6.3"
    assert codes["AUTHORITY_LEVEL"].refers is False
    within = check_company_rules(
        "CAR",
        EvaluationInputs(sum_insured=crore("20"), tariff_risk_code="CAR-007", duration_count=48, duration_unit="month", requested_tpl=crore("10"), escalation_percent=Decimal("20")),
    )
    assert [finding.code for finding in within.findings] == ["AUTHORITY_LEVEL"]
    ear = check_company_rules("EAR", EvaluationInputs(tariff_risk_code="EAR-126", testing_count=4, testing_unit="month"))
    assert {finding.code for finding in ear.findings} == {"RISK_TO_BE_REFERRED", "TESTING_PERIOD_TO_BE_REFERRED"}
    # A CAR rule is not applied to an EAR case: the testing clause is for erection risks only.
    assert check_company_rules("CAR", EvaluationInputs(testing_count=4, testing_unit="month")).findings == ()


def test_summary_shows_retrieved_clauses_and_company_findings(tmp_path: Path):
    store, case_id = ear_case(tmp_path)
    summary = store.run_underwriting(case_id)
    guidance = summary.guidance
    assert guidance.fictional_sample is True
    assert guidance.company_source == "fictional sample"
    by_id = {hit.clause.clause_id: hit for hit in guidance.hits}
    # The proposal asks for deliberate damage, which the sample guideline and treaty both name.
    assert "Add-on: Deliberate damage" in by_id["UWG-6.4"].topics
    assert "TRY-3.2" in by_id
    assert "UWG-4.1" in by_id
    assert any(hit.clause.kind == "TARIFF" and hit.clause.policy == "EAR" for hit in guidance.hits)
    assert not any(hit.clause.policy == "CAR" for hit in guidance.hits)
    assert summary.company.authority_level == "Underwriter"
    body = summary.as_dict()
    assert body["guidance"]["method"].startswith("Okapi BM25")
    assert body["company_rules"]["fictional_sample"] is True
    assert {"topic", "query"} == set(body["guidance"]["queries"][0])
    store.set_manual(case_id, {"sum_insured": "6000000000", "testing_months": "4"})
    large = store.run_underwriting(case_id)
    reasons = {reason.code: reason for reason in large.referral.reasons}
    assert "COMPANY_ABOVE_TREATY_CAPACITY" in reasons
    assert reasons["COMPANY_ABOVE_TREATY_CAPACITY"].basis == "company rule (FICTIONAL SAMPLE), clause TRY-2.1"
    assert "COMPANY_TESTING_PERIOD_TO_BE_REFERRED" in reasons
    assert "COMPANY_AUTHORITY_LEVEL" not in reasons


def test_case_page_marks_the_sample_and_cites_each_clause(tmp_path: Path):
    from underwriting.app import case_page

    store, case_id = ear_case(tmp_path)
    summary = store.run_underwriting(case_id)
    page = case_page(store.get_case(case_id), store.get_analysis(case_id), summary=summary)
    assert 'id="company-sample-notice"' in page
    assert 'id="authority-level">Underwriter</span>' in page
    assert 'id="guidance-source">fictional sample</span>' in page
    assert "<td>UWG-6.4</td>" in page
    assert "confidential, fictional sample" in page
    assert "does not interpret them" in page


def test_company_documents_in_word_and_pdf_split_into_clauses(tmp_path: Path, monkeypatch):
    from samples import build_pdf, document_bytes

    def fill(document) -> None:
        document.add_heading("Marine Cargo Appetite", level=0)
        document.add_heading("1. Projects", level=1)
        document.add_heading("1.1 Ports", level=2)
        document.add_paragraph("Port projects within 500 metres of the sea are referred to the Senior Underwriter.")
        document.add_heading("1.2 Jetties", level=2)
        document.add_paragraph("Jetty construction is referred to the Head of Engineering Underwriting.")

    folder = tmp_path / "company"
    folder.mkdir()
    (folder / "appetite.docx").write_bytes(document_bytes(fill))
    (folder / "limits.pdf").write_bytes(
        build_pdf(["2. Limits\n2.1 Capacity\nThe net retention is Rs 40 crore any one risk.\n2.2 Period\nUp to 60 months."])
    )
    (folder / "notes.pdf").write_bytes(build_pdf(["Treaty note without numbered headings."]))
    (folder / "catalog.json").write_text(
        json.dumps({"appetite.docx": {"prefix": "APP", "kind": "GUIDELINE", "confidential": "no", "policy": "CAR"}}),
        encoding="utf-8",
    )
    clauses = {clause.clause_id: clause for clause in load_company(folder)}
    assert clauses["APP-1.1"].text.startswith("Port projects within 500 metres")
    assert clauses["APP-1.2"].section.endswith("1 Projects > 1.2 Jetties")
    assert clauses["APP-1.1"].policy == "CAR" and clauses["APP-1.1"].confidential is False
    limits = [clause for clause in clauses.values() if clause.source == "limits.pdf"]
    assert {clause.section.split(" > ")[-1] for clause in limits} == {"2.1 Capacity", "2.2 Period"}
    # Not listed in the catalogue, so treated as confidential.
    assert all(clause.confidential for clause in limits)
    notes = [clause for clause in clauses.values() if clause.source == "notes.pdf"]
    assert len(notes) == 1 and notes[0].section == "Page 1"
    monkeypatch.setenv("UNDERWRITING_COMPANY_KNOWLEDGE", str(folder))
    hits = Index(corpus()).search("port projects sea", "CAR", COMPANY, 2)
    assert hits[0].clause.clause_id == "APP-1.1"
