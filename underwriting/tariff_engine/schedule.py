"""The basic rate schedules, read from the JSON that scripts/build_knowledge.py derives from the tariffs."""

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_DATA = Path(__file__).resolve().parent / "data"


@dataclass(frozen=True)
class ScheduleItem:
    item_id: str
    row: int
    risk_code: str | None
    risk_code_as_printed: str
    serial: str
    group: str | None
    description: str
    printed: tuple[str, ...]
    status: str
    rates: dict | None
    excess: dict | None
    provisional: bool
    instruction: str | None
    notes: tuple[str, ...]
    warnings: tuple[str, ...]
    page: int | None

    @property
    def label(self) -> str:
        name = f"{self.group}: {self.description}" if self.group else self.description
        code = self.risk_code or "no risk code"
        return f"{self.item_id} ({code}) {name}"


@dataclass(frozen=True)
class Schedule:
    policy_type: str
    source: dict
    columns: tuple[str, ...]
    items: tuple[ScheduleItem, ...]


@lru_cache(maxsize=None)
def load_schedule(policy_type: str) -> Schedule:
    body = json.loads((_DATA / f"{policy_type.lower()}_basic_rates.json").read_text(encoding="utf-8"))
    items = tuple(
        ScheduleItem(
            item_id=raw["item_id"],
            row=raw["row"],
            risk_code=raw["risk_code"],
            risk_code_as_printed=raw["risk_code_as_printed"],
            serial=raw["serial"],
            group=raw["group"],
            description=raw["description"],
            printed=tuple(raw["printed"]),
            status=raw["status"],
            rates=raw["rates"],
            excess=raw["excess"],
            provisional=raw["provisional"],
            instruction=raw["instruction"],
            notes=tuple(raw["notes"]),
            warnings=tuple(raw["warnings"]),
            page=raw["page"],
        )
        for raw in body["items"]
    )
    return Schedule(body["policy_type"], body["source"], tuple(body["columns"]), items)


def find_item(policy_type: str, key: str) -> tuple[ScheduleItem | None, str | None]:
    """Find one schedule row by its item id or by its printed risk code. Never picks between two rows."""
    wanted = key.strip().upper()
    schedule = load_schedule(policy_type)
    for item in schedule.items:
        if item.item_id == wanted:
            return item, None
    matches = [item for item in schedule.items if item.risk_code == wanted]
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        rows = ", ".join(item.item_id for item in matches)
        return None, f"risk code {wanted} is printed on more than one schedule row ({rows}); give the item id"
    return None, f"{key.strip()} is not an item id or a risk code in the {policy_type} rate schedule"


def suggest_items(policy_type: str, text: str, limit: int = 5) -> tuple[ScheduleItem, ...]:
    """Rows whose wording shares the most words with the text. A suggestion for a person, never a selection."""
    words = set(_words(text))
    if not words:
        return ()
    scored = []
    for item in load_schedule(policy_type).items:
        own = set(_words(f"{item.group or ''} {item.description}"))
        shared = words & own
        if shared:
            scored.append((len(shared), -item.row, item))
    scored.sort(reverse=True)
    return tuple(item for _score, _row, item in scored[:limit])


_STOP = {"and", "the", "for", "not", "with", "other", "than", "upto", "above", "exceeding", "plant", "plants", "project", "works"}


def _words(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z]{3,}", text.lower()) if word not in _STOP]
