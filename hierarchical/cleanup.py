from typing import Any
import re

from docling.datamodel.document import ConversionResult
from docling_core.types.doc.document import DocItem, DoclingDocument, ListItem, RefItem, SectionHeaderItem, TextItem

from hierarchical.block_classifier import classify_blocks
from hierarchical.types.document_block import DocumentBlock


def _strip_heading_prefix(text: str) -> str:
    normalized = " ".join(text.split()).strip()
    if not normalized:
        return ""
    patterns = (
        r"^step\s+\d+[.)-]?\s*",
        r"^\d+(?:\.\d+)*(?:[.)-]?\s*|(?=[A-Za-z]))",
        r"^[A-Z](?:[.)-]?\s+)",
        r"^[IVXLCDM]+(?:[.)-]?\s+)",
    )
    for pattern in patterns:
        stripped = re.sub(pattern, "", normalized, count=1, flags=re.IGNORECASE).strip()
        if stripped != normalized:
            return stripped
    return normalized


def normalize_list_item_content(text: str, orig: str | None = None) -> tuple[str, str, bool, str]:
    source = (orig or text or "").strip()
    if re.match(r"^\s*step\s+\d+", source, flags=re.IGNORECASE):
        stripped = source
    else:
        stripped = _strip_heading_prefix(source)
    stripped = re.sub(r"^\s*[•·▪◦]+\s*", "", stripped).strip()
    normalized_text = stripped if stripped else source
    normalized_orig = source
    return normalized_text, normalized_orig, False, "-"


def _normalize_repeated_block_text(text: str) -> str:
    normalized = " ".join(text.split()).strip().lower()
    return normalized.strip("-:| ")


def _looks_like_repeated_title_block(text: str) -> bool:
    normalized = " ".join(text.split()).strip()
    if not normalized:
        return False
    stripped = re.sub(
        r"^\s*(?:step\s+\d+|[一二三四五六七八九十百千]+、|\d+(?:\.\d+)*|[A-Z]|[IVXLCDM]+)[.)]?\s*",
        "",
        normalized,
        flags=re.IGNORECASE,
    )
    sentence_like = normalized.endswith(".") or any(symbol in normalized for symbol in (",", ";"))
    all_caps_like = bool(re.search(r"[A-Z]", normalized)) and normalized == normalized.upper()
    title_case_like = stripped == stripped.title() and len(stripped.split()) <= 6
    numbered_heading_like = bool(re.match(r"^\s*\d+(?:\.\d+)*", normalized))
    return not sentence_like and (all_caps_like or title_case_like or numbered_heading_like)


def detect_repeated_invalid_refs(result: ConversionResult) -> set[str]:
    blocks = []
    for item, _ in result.document.iterate_items():
        if not isinstance(item, (SectionHeaderItem, TextItem, ListItem)):
            continue
        text = item.orig if isinstance(item, ListItem) and getattr(item, "orig", None) else item.text
        if not text or not item.prov:
            continue
        prov = item.prov[0]
        blocks.append(
            DocumentBlock(
                reference=item.self_ref,
                text=text,
                page_no=prov.page_no,
                bbox=(prov.bbox.l, prov.bbox.t, prov.bbox.r, prov.bbox.b),
                item_type=item.label.value if hasattr(item.label, "value") else str(item.label),
                source_kind=type(item).__name__,
                font_size=prov.bbox.height,
                is_bold=False,
                is_italic=False,
                top_left=prov.bbox.t,
            )
        )
    classifications = classify_blocks(blocks)
    grouped: dict[str, list[tuple[DocItem, int, float]]] = {}
    for item, _ in result.document.iterate_items():
        text = None
        if isinstance(item, (SectionHeaderItem, TextItem, ListItem)):
            text = item.orig if isinstance(item, ListItem) and getattr(item, "orig", None) else item.text
        if not text or not item.prov:
            continue
        normalized = _normalize_repeated_block_text(text)
        if not normalized:
            continue
        prov = item.prov[0]
        grouped.setdefault(normalized, []).append((item, prov.page_no, prov.bbox.t))

    refs_to_remove: set[str] = set()
    for entries in grouped.values():
        pages = {page_no for _, page_no, _ in entries}
        if len(pages) < 2:
            continue
        text = entries[0][0].text
        ordered_entries = sorted(entries, key=lambda entry: (entry[1], entry[2], entry[0].self_ref))
        first_ref = ordered_entries[0][0].self_ref
        classification = classifications.get(first_ref)
        if classification is not None and classification.category == "contact_or_brand":
            refs_to_remove.update(item.self_ref for item, _, _ in ordered_entries)
            continue
        if (
            classification is not None
            and classification.category in {"repeated_header_footer", "repeated_title_block"}
        ) or _looks_like_repeated_title_block(text):
            refs_to_remove.update(item.self_ref for item, _, _ in ordered_entries[1:])
    return refs_to_remove


def _is_orphan_marker_text(text: str) -> bool:
    normalized = " ".join((text or "").split()).strip()
    return bool(re.fullmatch(r"(?:\(?\d+\)?[.、)]?|[A-Z][.)]?|[IVXLCDM]+[.)]?)", normalized, flags=re.IGNORECASE))


def merge_orphan_marker_list_items(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = [{**entry, "remove": bool(entry.get("remove", False))} for entry in entries]
    for index in range(len(merged) - 1):
        current = merged[index]
        next_entry = merged[index + 1]
        if current.get("remove") or next_entry.get("remove"):
            continue
        if current.get("kind") != "ListItem":
            continue
        if current.get("parent_ref") != next_entry.get("parent_ref"):
            continue
        current_text = str(current.get("text") or "")
        next_text = str(next_entry.get("text") or "")
        if not _is_orphan_marker_text(current_text):
            continue
        if next_entry.get("kind") == "SectionHeaderItem" or _is_orphan_marker_text(next_text):
            continue
        current_orig = str(current.get("orig") or current_text).strip()
        next_orig = str(next_entry.get("orig") or next_text).strip()
        current["text"] = next_text.strip()
        current["orig"] = f"{current_orig} {next_orig}".strip()
        next_entry["remove"] = True
    return merged


def merge_orphan_marker_list_items_in_doc(doc: DoclingDocument) -> set[str]:
    refs_to_remove: set[str] = set()
    parent_refs: set[str] = set()
    for item, _ in doc.iterate_items(with_groups=True):
        if item.parent is not None:
            parent_refs.add(item.parent.cref)

    for parent_ref in parent_refs:
        parent = RefItem(cref=parent_ref).resolve(doc)
        entries: list[dict[str, object]] = []
        for child_ref in parent.children:
            child = child_ref.resolve(doc)
            entries.append(
                {
                    "reference": child.self_ref,
                    "kind": type(child).__name__,
                    "text": getattr(child, "text", ""),
                    "orig": getattr(child, "orig", None),
                    "parent_ref": parent_ref,
                    "remove": False,
                }
            )
        merged_entries = merge_orphan_marker_list_items(entries)
        for entry in merged_entries:
            child = RefItem(cref=str(entry["reference"])).resolve(doc)
            if entry.get("remove"):
                refs_to_remove.add(child.self_ref)
                continue
            if isinstance(child, ListItem):
                child.text = str(entry.get("text") or child.text)
                if getattr(child, "orig", None) is not None:
                    child.orig = str(entry.get("orig") or child.orig)
    return refs_to_remove
