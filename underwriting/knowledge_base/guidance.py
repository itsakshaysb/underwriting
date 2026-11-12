"""Retrieve the tariff pages and company clauses that bear on a case. It finds and cites; it interprets nothing."""

from dataclasses import dataclass

from underwriting.addon_engine.engine import AddOnResult
from underwriting.document_intelligence.models import FieldStatus, StructuredRisk
from underwriting.document_intelligence.values import format_value
from underwriting.exposure_engine.exposure import Exposure
from underwriting.knowledge_base.corpus import Clause, company_dir, corpus, SAMPLE_DIR
from underwriting.knowledge_base.retriever import index_for
from underwriting.tariff_engine.models import EvaluationInputs
from underwriting.tariff_engine.schedule import find_item

_COMPANY = ("GUIDELINE", "TREATY", "AUTHORITY", "OTHER")
_EXPOSURE_WORDS = {
    "EARTHQUAKE": "earthquake zone seismic",
    "EARTHQUAKE_ZONE_CONFLICT": "earthquake zone",
    "FLOOD": "flood inundation river drainage",
    "FIRE_PROTECTION": "fire protection site",
    "TESTING": "testing period commissioning hot testing",
    "SURROUNDING_PROPERTY": "surrounding property",
    "THIRD_PARTY_LIABILITY": "third party liability limit",
    "ESCALATION": "escalation sum insured",
    "CPM": "construction plant machinery",
    "IMPORTED_EQUIPMENT": "customs duty air freight imported",
    "MAINTENANCE": "maintenance period extended maintenance",
    "LARGE_PROJECT": "sum insured capacity authority large project",
    "OUT_OF_TARIFF": "sum insured capacity facultative reinsurance",
    "EARTHQUAKE_PERIOD": "policy period long construction period",
}
_EXCERPT = 420
_MOST_COMPANY = 12
_MOST_TARIFF = 6


@dataclass(frozen=True)
class GuidanceHit:
    clause: Clause
    score: float
    topics: tuple[str, ...]

    @property
    def excerpt(self) -> str:
        text = self.clause.text
        return text if len(text) <= _EXCERPT else text[:_EXCERPT].rsplit(" ", 1)[0] + " ..."

    def as_dict(self) -> dict:
        return {**self.clause.as_dict(), "excerpt": self.excerpt, "score": self.score, "topics": list(self.topics)}


@dataclass(frozen=True)
class GuidanceResult:
    company_source: str
    fictional_sample: bool
    clauses_indexed: int
    company_clauses_indexed: int
    queries: tuple[tuple[str, str], ...]
    hits: tuple[GuidanceHit, ...]

    def as_dict(self) -> dict:
        return {
            "company_source": self.company_source,
            "fictional_sample": self.fictional_sample,
            "clauses_indexed": self.clauses_indexed,
            "company_clauses_indexed": self.company_clauses_indexed,
            "method": "Okapi BM25 over tariff pages and company clauses, filtered by policy type",
            "queries": [{"topic": topic, "query": query} for topic, query in self.queries],
            "hits": [hit.as_dict() for hit in self.hits],
        }


def case_queries(
    policy_type: str,
    risk: StructuredRisk,
    inputs: EvaluationInputs,
    exposures: tuple[Exposure, ...],
    addons: AddOnResult,
) -> list[tuple[str, str]]:
    """One search per topic the case raises. Each is built from the case's own facts, so it can be read and checked."""
    queries: list[tuple[str, str]] = []
    described = []
    if inputs.tariff_risk_code:
        item, _problem = find_item(policy_type, inputs.tariff_risk_code)
        if item is not None:
            described.append(f"{item.group or ''} {item.description}")
    for name in ("project_type", "project_description"):
        fact = getattr(risk, name)
        if fact.status is FieldStatus.EXTRACTED:
            described.append(format_value(fact.value))
    if described:
        queries.append(("Nature of the project", " ".join(described)))
    for exposure in exposures:
        extra = _EXPOSURE_WORDS.get(exposure.code)
        if extra:
            queries.append((exposure.title, extra))
    for addon in addons.requested:
        queries.append((f"Add-on: {addon.requested}", addon.requested))
    queries.append(("Authority and capacity", "authority sum insured treaty capacity"))
    queries.append(("Information required", "information required submission proposal form"))
    return queries


def retrieve_guidance(
    policy_type: str,
    risk: StructuredRisk,
    inputs: EvaluationInputs,
    exposures: tuple[Exposure, ...],
    addons: AddOnResult,
    company_per_topic: int = 2,
    tariff_per_topic: int = 1,
) -> GuidanceResult:
    clauses = corpus()
    index = index_for(clauses)
    queries = case_queries(policy_type, risk, inputs, exposures, addons)
    best: dict[str, tuple[Clause, float, list[str]]] = {}
    for topic, query in queries:
        found = index.search(query, policy_type, _COMPANY, company_per_topic)
        found += index.search(query, policy_type, ("TARIFF",), tariff_per_topic)
        for hit in found:
            held = best.get(hit.clause.clause_id)
            if held is None:
                best[hit.clause.clause_id] = (hit.clause, hit.score, [topic])
            else:
                held[2].append(topic)
                if hit.score > held[1]:
                    best[hit.clause.clause_id] = (held[0], hit.score, held[2])
    ranked = [GuidanceHit(clause, score, tuple(dict.fromkeys(topics))) for clause, score, topics in best.values()]
    ranked.sort(key=lambda hit: (-hit.score, hit.clause.clause_id))
    hits = [hit for hit in ranked if hit.clause.kind != "TARIFF"][:_MOST_COMPANY]
    hits += [hit for hit in ranked if hit.clause.kind == "TARIFF"][:_MOST_TARIFF]
    folder = company_dir()
    company = [clause for clause in clauses if clause.kind != "TARIFF"]
    return GuidanceResult(
        company_source="none" if folder is None else ("fictional sample" if folder == SAMPLE_DIR else str(folder)),
        fictional_sample=folder == SAMPLE_DIR,
        clauses_indexed=len(clauses),
        company_clauses_indexed=len(company),
        queries=tuple(queries),
        hits=tuple(hits),
    )
