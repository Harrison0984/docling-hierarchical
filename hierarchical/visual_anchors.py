from hierarchical.types.anchor import VisualAnchor
from hierarchical.types.document_block import DocumentBlock


def build_visual_anchors(blocks: list[DocumentBlock]) -> list[VisualAnchor]:
    font_sizes = [block.font_size for block in blocks if block.font_size > 0]
    median_font = sorted(font_sizes)[len(font_sizes) // 2] if font_sizes else 0.0
    anchors: list[VisualAnchor] = []
    for block in blocks:
        if block.page_region != "top":
            continue
        if (block.indent or 0.0) > 12.0:
            continue
        if median_font and block.font_size < median_font * 1.2:
            continue
        anchors.append(
            VisualAnchor(
                reference=block.reference,
                level_hint=1,
                confidence=0.7,
                reason="top_prominent_block",
            )
        )
    return anchors
