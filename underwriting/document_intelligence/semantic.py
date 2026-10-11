from typing import Protocol


class SemanticExtractor(Protocol):
    def enrich(self, document_text: str) -> tuple[object, ...]:
        pass


class NoLlmExtractor:
    def enrich(self, document_text: str) -> tuple[object, ...]:
        return ()


def llm_calls_enabled() -> bool:
    return False
