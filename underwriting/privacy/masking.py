"""Replace names and contact details with placeholders before any text goes to an outside service.

The mapping from placeholder to original stays in this process. If a known party name can still be found in the
masked text, the text is not safe to send, and the caller must not send it.

Masking lowers what is exposed. It cannot promise that a document holds no other identifying detail.
"""

import re
from dataclasses import dataclass, field

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<![\d.,])(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?![\d,])")
_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]\b")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_GENERIC = {
    "principal", "contractor", "contractors", "subcontractor", "subcontractors", "sub", "and", "the", "jointly",
    "insured", "owner", "employer", "both", "all", "parties", "as", "above", "self",
}
_MINIMUM_NAME = 4


class MaskingFailed(Exception):
    """A known name is still present after masking. Nothing may be sent."""


def party_names(values: list[str]) -> list[str]:
    """The names worth masking from party fields: the part before the address, when it is more than role words."""
    names: list[str] = []
    for value in values:
        for part in (value, value.split(",")[0]):
            cleaned = " ".join(part.split()).strip(" .")
            tokens = re.findall(r"[a-z]+", cleaned.casefold())
            if len(cleaned) < _MINIMUM_NAME or not tokens or all(token in _GENERIC for token in tokens):
                continue
            if cleaned not in names:
                names.append(cleaned)
    return sorted(names, key=len, reverse=True)


@dataclass
class Masker:
    names: list[str]
    _forward: dict[str, str] = field(default_factory=dict)
    _back: dict[str, str] = field(default_factory=dict)
    _counts: dict[str, int] = field(default_factory=dict)

    def _placeholder(self, kind: str, original: str) -> str:
        key = f"{kind}:{original.casefold()}"
        if key not in self._forward:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            token = f"[{kind}_{self._counts[kind]}]"
            self._forward[key] = token
            self._back[token] = original
        return self._forward[key]

    def mask(self, text: str) -> str:
        masked = text
        for name in self.names:
            pattern = re.compile(re.escape(name).replace(r"\ ", r"\s+"), re.IGNORECASE)
            masked = pattern.sub(lambda found, name=name: self._placeholder("PARTY", name), masked)
        for kind, pattern in (("EMAIL", _EMAIL), ("GSTIN", _GSTIN), ("PAN", _PAN), ("PHONE", _PHONE)):
            masked = pattern.sub(lambda found, kind=kind: self._placeholder(kind, found.group(0)), masked)
        return masked

    def leaks(self, text: str) -> list[str]:
        flat = " ".join(text.split()).casefold()
        return [name for name in self.names if " ".join(name.split()).casefold() in flat]

    def mask_or_fail(self, text: str) -> str:
        masked = self.mask(text)
        found = self.leaks(masked)
        if found:
            raise MaskingFailed(f"{len(found)} known name(s) could still be found after masking")
        return masked

    def unmask(self, text: str) -> str:
        restored = text
        for token, original in self._back.items():
            restored = restored.replace(token, original)
        return restored

    @property
    def replaced(self) -> dict[str, int]:
        return dict(self._counts)
