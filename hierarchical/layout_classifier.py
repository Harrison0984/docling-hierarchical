from dataclasses import dataclass
import re

from hierarchical.types.document_block import DocumentBlock


@dataclass(frozen=True)
class LayoutClassification:
    category: str
    confidence: float


def normalize_block_text(text: str) -> str:
    return " ".join(text.split()).strip().lower().strip("-:| ")


def _is_contact_or_brand(block: DocumentBlock) -> bool:
    lowered = block.text.lower()
    normalized = " ".join(lowered.split())
    looks_like_street_address = bool(
        re.search(
            r"^\d+[a-z0-9#,\- ]*\b(?:drive|dr\.|street|st\.|road|rd\.|avenue|ave\.|suite|ste\.|boulevard|blvd\.|lane|ln\.|way)\b",
            normalized,
        )
    )
    return (
        "有限公司" in block.text
        or "有限责任公司" in block.text
        or
        "www." in lowered
        or "http://" in lowered
        or "https://" in lowered
        or ".com" in lowered
        or ".cn" in lowered
        or "@" in lowered
        or "e-mail:" in lowered
        or "email:" in lowered
        or "tel:" in lowered
        or "fax:" in lowered
        or looks_like_street_address
    )


def _is_table_or_form(block: DocumentBlock) -> bool:
    text = block.text
    pipe_count = text.count("|")
    newline_count = text.count("\n")
    digit_count = sum(ch.isdigit() for ch in text)
    alpha_count = sum(ch.isalpha() for ch in text)
    has_dense_grid = pipe_count >= 4 or ("----" in text and newline_count >= 1)
    ratio_digits = digit_count / max(digit_count + alpha_count, 1)
    return has_dense_grid or (newline_count >= 3 and ratio_digits > 0.3)


def _is_toc_line(block: DocumentBlock) -> bool:
    normalized = " ".join(block.text.split()).strip()
    return bool(re.search(r"\.{3,}\s*\d+\s*$", normalized))


def _is_caption(block: DocumentBlock) -> bool:
    normalized = " ".join(block.text.split()).strip()
    return bool(re.match(r"^(figure|fig\.|table)\s+[a-z0-9.\-]+$", normalized, flags=re.IGNORECASE))


def _is_header_footer(block: DocumentBlock) -> bool:
    return block.page_region in {"top", "bottom"} and block.font_size >= 11 and block.indent == 0.0


def classify_layout_block(block: DocumentBlock) -> LayoutClassification:
    if _is_contact_or_brand(block):
        return LayoutClassification(category="contact_or_brand", confidence=0.95)
    if _is_toc_line(block):
        return LayoutClassification(category="toc_line", confidence=0.9)
    if _is_table_or_form(block):
        return LayoutClassification(category="table_or_form", confidence=0.9)
    if _is_caption(block):
        return LayoutClassification(category="caption", confidence=0.8)
    if _is_header_footer(block):
        return LayoutClassification(category="header_footer", confidence=0.75)
    return LayoutClassification(category="body", confidence=0.6)


def classify_layout_blocks(blocks: list[DocumentBlock]) -> dict[str, LayoutClassification]:
    return {block.reference: classify_layout_block(block) for block in blocks}
