import re

from hierarchical.heading_groups import extract_numbering_prefix, extract_step_prefix
from hierarchical.types.anchor import NumberingAnchor
from hierarchical.types.document_block import DocumentBlock


_CHINESE_NUMBERS = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _extract_chinese_prefix(text: str) -> tuple[int, ...] | None:
    match = re.match(r"^\s*([一二三四五六七八九十]+)、", " ".join(text.split()))
    if not match:
        return None
    value = _CHINESE_NUMBERS.get(match.group(1))
    if value is None:
        return None
    return (value,)


def _looks_like_contact_or_brand(text: str) -> bool:
    normalized = " ".join(text.split()).strip().lower()
    if not normalized:
        return False
    if "www." in normalized or ".com" in normalized or ".cn" in normalized or "@" in normalized:
        return True
    if "有限公司" in text:
        return True
    return False


def _looks_like_non_structural_code(text: str) -> bool:
    normalized = " ".join(text.split()).strip()
    if " " in normalized or len(normalized) < 6:
        return False
    if not re.fullmatch(r"[A-Z0-9-]+", normalized):
        return False
    has_alpha = any(char.isalpha() for char in normalized)
    has_digit = any(char.isdigit() for char in normalized)
    return has_alpha and has_digit


def build_numbering_anchors(blocks: list[DocumentBlock]) -> list[NumberingAnchor]:
    anchors: list[NumberingAnchor] = []
    current_context_ref: str | None = None
    current_context_kind: str | None = None
    current_context_level = 1
    current_context_numbering_path: tuple[int | str, ...] | None = None
    current_context_font_size = 0.0
    current_context_indent = 0.0

    for block in sorted(blocks, key=lambda item: (item.page_no, item.reading_order, item.reference)):
        numbering_path = block.numbering_path or extract_numbering_prefix(block.text)
        numbering_kind = block.numbering_kind
        if numbering_path:
            numbering_kind = numbering_kind or "decimal"
        else:
            step_prefix = extract_step_prefix(block.text)
            if step_prefix is not None:
                numbering_path = (step_prefix,)
                numbering_kind = "step"
            else:
                chinese_prefix = _extract_chinese_prefix(block.text)
                if chinese_prefix is not None:
                    numbering_path = chinese_prefix
                    numbering_kind = "chinese"

        if _looks_like_non_structural_code(block.text):
            numbering_path = None
            numbering_kind = None

        if not numbering_path or not numbering_kind:
            if block.source_kind == "SectionHeaderItem":
                if _looks_like_contact_or_brand(block.text) or _looks_like_non_structural_code(block.text):
                    continue
                is_strong_section_context = (
                    current_context_ref is None
                    or block.page_region == "top"
                    or (
                        (block.indent is not None and block.indent <= current_context_indent)
                        and block.font_size >= current_context_font_size
                    )
                )
                if not is_strong_section_context:
                    continue
                current_context_ref = block.reference
                current_context_kind = "section"
                current_context_level = 1
                current_context_numbering_path = None
                current_context_font_size = block.font_size
                current_context_indent = block.indent
            continue

        level_hint = len(numbering_path)
        parent_reference = None
        should_attach_to_context = False
        is_list_item = block.source_kind == "ListItem"
        if numbering_kind == "decimal" and len(numbering_path) >= 2 and numbering_path[-1] == 0:
            level_hint = len(numbering_path) - 1
        elif (
            numbering_kind == "decimal"
            and len(numbering_path) >= 2
            and current_context_ref is not None
            and current_context_kind == "decimal"
            and current_context_numbering_path
            and len(current_context_numbering_path) >= 2
            and current_context_numbering_path[-1] == 0
            and numbering_path[0] == current_context_numbering_path[0]
        ):
            level_hint = current_context_level + 1
            parent_reference = current_context_ref
            should_attach_to_context = True
        elif (
            numbering_kind == "decimal"
            and len(numbering_path) == 1
            and current_context_ref is not None
            and (
                current_context_kind == "chinese"
                or (
                    is_list_item
                    and current_context_kind == "decimal"
                )
                or (
                    current_context_kind == "section"
                    and block.page_region != "top"
                    and (
                        block.indent > current_context_indent
                        or block.font_size < current_context_font_size
                    )
                )
                or (
                    current_context_kind == "decimal"
                    and current_context_numbering_path is not None
                    and len(current_context_numbering_path) >= 2
                    and current_context_numbering_path[-1] == 0
                    and (
                        block.indent > current_context_indent
                        or block.font_size < current_context_font_size
                    )
                )
            )
        ):
            level_hint = current_context_level + 1
            parent_reference = current_context_ref
            should_attach_to_context = True
        elif (
            numbering_kind == "step"
            and current_context_ref is not None
        ):
            level_hint = current_context_level + 1
            parent_reference = current_context_ref
            should_attach_to_context = True
        anchors.append(
            NumberingAnchor(
                reference=block.reference,
                numbering_kind=numbering_kind,
                numbering_path=numbering_path,
                group_id=f"{numbering_kind}:{'.'.join(map(str, numbering_path[:-1]))}",
                level_hint=max(level_hint, 1),
                confidence=0.95,
                parent_reference=parent_reference,
            )
        )
        if numbering_kind in {"chinese", "decimal"} and max(level_hint, 1) == 1 and not should_attach_to_context:
            current_context_ref = block.reference
            current_context_kind = numbering_kind
            current_context_level = max(level_hint, 1)
            current_context_numbering_path = numbering_path
            current_context_font_size = block.font_size
            current_context_indent = block.indent
    return anchors
