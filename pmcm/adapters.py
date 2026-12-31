"""Local extension contracts. Retrieved text is always untrusted data."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TokenCount:
    tokens: int
    measured: bool
    method: str


class Tokenizer(Protocol):
    def count(self, content: str) -> TokenCount: ...


class Retrieval(Protocol):
    def search(self, selector: str, query: str, *, limit: int = 20) -> list[dict]: ...


class Summarizer(Protocol):
    def compact(self, content: str, max_bytes: int) -> str: ...


class SessionOrchestrator(Protocol):
    def transition(self, previous: str | None, successor: str) -> dict: ...


class ModelAdapter(Protocol):
    def summarize(self, content: str, max_bytes: int) -> str: ...


class AgentAdapter(Protocol):
    def prepare(self, package: dict) -> dict: ...


class ByteEstimator:
    def count(self, content):
        return TokenCount(len(content.encode("utf-8")), False, "utf8_bytes")


class DeterministicSummarizer:
    def compact(self, content, max_bytes):
        normalized = " ".join(content.split())
        encoded = normalized.encode("utf-8")
        if len(encoded) <= max_bytes:
            return normalized
        return encoded[:max(0, max_bytes - 3)].decode("utf-8", errors="ignore") + "..." if max_bytes >= 3 else ""


class LogicalTransitions:
    def transition(self, previous, successor):
        return {"adapter": "local_simulation", "previous": previous, "successor": successor}


class MockModel:
    def summarize(self, content, max_bytes):
        return DeterministicSummarizer().compact(content, max_bytes)


class MockAgent:
    def prepare(self, package):
        return {"adapter": "local_simulation", "package": package}
