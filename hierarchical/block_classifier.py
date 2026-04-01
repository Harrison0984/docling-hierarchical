from dataclasses import dataclass
import re

from hierarchical.types.document_block import DocumentBlock


@dataclass(frozen=True)
class BlockClassification:
    category: str
    confidence: float


def normalize_block_text(text: str) -> str:
    return " ".join(text.split()).strip().lower().strip("-:| ")


def is_url_or_contact_block(block: DocumentBlock) -> bool:
    lowered = block.text.lower()
    return (
        "www." in lowered
        or "http://" in lowered
        or "https://" in lowered
        or ".com" in lowered
        or ".cn" in lowered
        or "@" in lowered
    )


def is_table_or_example_block(block: DocumentBlock) -> bool:
    text = block.text
    pipe_count = text.count("|")
    newline_count = text.count("\n")
    digit_count = sum(ch.isdigit() for ch in text)
    alpha_count = sum(ch.isalpha() for ch in text)
    has_dense_grid = pipe_count >= 4 or ("----" in text and newline_count >= 1)
    ratio_digits = digit_count / max(digit_count + alpha_count, 1)
    return has_dense_grid or (newline_count >= 3 and ratio_digits > 0.3)


def is_heading_like_phrase(block: DocumentBlock) -> bool:
    normalized = " ".join(block.text.split()).strip()
    if not normalized:
        return False
    sentence_like = normalized.endswith(".") or any(symbol in normalized for symbol in (",", ";"))
    short_phrase = len(normalized.split()) <= 8
    prominent_style = block.font_size >= 11 or block.is_bold
    return prominent_style and short_phrase and not sentence_like


def classify_block(
    block: DocumentBlock,
    repeated_count: int = 1,
    repeated_pages: int = 1,
) -> BlockClassification:
    if is_url_or_contact_block(block):
        return BlockClassification(category="url_contact", confidence=0.95)
    if is_table_or_example_block(block):
        return BlockClassification(category="table_example", confidence=0.85)
    if repeated_pages >= 2 and repeated_count >= 2 and block.top_left <= 120:
        return BlockClassification(category="repeated_header_footer", confidence=0.9)
    if repeated_pages >= 2 and repeated_count >= 2 and is_heading_like_phrase(block):
        return BlockClassification(category="repeated_title_block", confidence=0.8)
    if is_heading_like_phrase(block):
        return BlockClassification(category="heading_candidate", confidence=0.7)
    return BlockClassification(category="body", confidence=0.6)


def classify_blocks(blocks: list[DocumentBlock]) -> dict[str, BlockClassification]:
    repeated: dict[str, list[DocumentBlock]] = {}
    for block in blocks:
        normalized = normalize_block_text(block.text)
        if normalized:
            repeated.setdefault(normalized, []).append(block)

    classified: dict[str, BlockClassification] = {}
    for block in blocks:
        normalized = normalize_block_text(block.text)
        group = repeated.get(normalized, [])
        pages = {entry.page_no for entry in group}
        classified[block.reference] = classify_block(
            block,
            repeated_count=len(group),
            repeated_pages=len(pages),
        )
    return classified
