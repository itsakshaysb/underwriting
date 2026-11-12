"""Lexical retrieval (Okapi BM25) over the clauses. It runs in this process; nothing is sent anywhere.

BM25 scores a clause by the query words it holds, giving more weight to words that are rare across the clauses
and allowing for the length of the clause. It is exact and repeatable: the same query on the same clauses gives
the same order.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from underwriting.knowledge_base.corpus import Clause

_K1 = 1.5
_B = 0.75
_STOP = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the this to was were will with not no "
    "any all per shall may such which than then there their under upto up into out over above below also only "
    "rs inr no nos etc".split()
)


def words(text: str) -> list[str]:
    found = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in _STOP or len(word) < 2:
            continue
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        found.append(word)
    return found


@dataclass(frozen=True)
class Hit:
    clause: Clause
    score: float
    matched: tuple[str, ...]


class Index:
    def __init__(self, clauses: tuple[Clause, ...]) -> None:
        self.clauses = clauses
        self._counts = [Counter(words(f"{clause.section} {clause.text}")) for clause in clauses]
        self._lengths = [sum(count.values()) for count in self._counts]
        total = len(clauses)
        self._average = (sum(self._lengths) / total) if total else 0.0
        seen: Counter = Counter()
        for count in self._counts:
            seen.update(count.keys())
        self._idf = {term: math.log(1 + (total - number + 0.5) / (number + 0.5)) for term, number in seen.items()}

    def search(
        self,
        query: str,
        policy: str | None = None,
        kinds: tuple[str, ...] | None = None,
        limit: int = 5,
    ) -> list[Hit]:
        terms = list(dict.fromkeys(words(query)))
        hits: list[Hit] = []
        for position, clause in enumerate(self.clauses):
            if policy is not None and clause.policy not in (policy, "BOTH"):
                continue
            if kinds is not None and clause.kind not in kinds:
                continue
            count = self._counts[position]
            matched = [term for term in terms if term in count]
            # One shared word out of several is a coincidence, not a match.
            if len(matched) < min(2, len(terms)):
                continue
            length = self._lengths[position]
            score = 0.0
            for term in matched:
                frequency = count[term]
                score += self._idf[term] * frequency * (_K1 + 1) / (
                    frequency + _K1 * (1 - _B + _B * length / self._average)
                )
            hits.append(Hit(clause, round(score, 4), tuple(matched)))
        hits.sort(key=lambda hit: (-hit.score, hit.clause.clause_id))
        return hits[:limit]


@lru_cache(maxsize=8)
def index_for(clauses: tuple[Clause, ...]) -> Index:
    return Index(clauses)
