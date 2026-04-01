import re

from hierarchical.types.anchor import OutlineAnchor
from hierarchical.types.document_block import DocumentBlock


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


def _strip_numbering(text: str) -> str:
    return re.sub(
        r"^\s*(?:step\s+\d+|[一二三四五六七八九十百千]+、|\d+(?:\.\d+)*|[A-Z]|[IVXLCDM]+)[.)]?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )


def build_outline_anchors(blocks: list[DocumentBlock], entries: list) -> list[OutlineAnchor]:
    matched_refs: set[str] = set()
    anchors: list[OutlineAnchor] = []
    for entry in sorted(entries, key=lambda item: (item.page_no, item.level_hint, item.source, item.title)):
        entry_key = _normalize(entry.title)
        entry_text_key = _normalize(_strip_numbering(entry.title))
        best_block = None
        for block in blocks:
            if block.reference in matched_refs:
                continue
            if block.page_no != entry.page_no:
                continue
            block_key = _normalize(block.text)
            block_text_key = _normalize(_strip_numbering(block.text))
            if (
                block_key == entry_key
                or block_key.startswith(entry_key)
                or entry_key.startswith(block_key)
                or (entry_text_key and block_text_key == entry_text_key)
            ):
                best_block = block
                break
        if best_block is None:
            continue
        matched_refs.add(best_block.reference)
        anchors.append(
            OutlineAnchor(
                reference=best_block.reference,
                title=best_block.text,
                page_no=best_block.page_no,
                level_hint=entry.level_hint,
                source=entry.source,
                confidence=entry.confidence,
            )
        )
    return anchors
