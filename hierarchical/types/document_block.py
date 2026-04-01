from dataclasses import dataclass


@dataclass(frozen=True)
class DocumentBlock:
    reference: str
    text: str
    page_no: int
    bbox: tuple[float, float, float, float]
    item_type: str
    source_kind: str
    font_size: float
    is_bold: bool
    is_italic: bool
    top_left: float
    reading_order: int = 0
    font_weight: float | None = None
    font_family: str | None = None
    indent: float | None = None
    line_gap_before: float | None = None
    line_gap_after: float | None = None
    page_region: str | None = None
    numbering_kind: str | None = None
    numbering_path: tuple[int | str, ...] | None = None
    numbering_group_key: str | None = None
