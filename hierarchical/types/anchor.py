from dataclasses import dataclass


@dataclass(frozen=True)
class OutlineAnchor:
    reference: str
    title: str
    page_no: int
    level_hint: int
    source: str
    confidence: float


@dataclass(frozen=True)
class NumberingAnchor:
    reference: str
    numbering_kind: str
    numbering_path: tuple[int | str, ...]
    group_id: str
    level_hint: int
    confidence: float
    parent_reference: str | None = None


@dataclass(frozen=True)
class VisualAnchor:
    reference: str
    level_hint: int
    confidence: float
    reason: str
