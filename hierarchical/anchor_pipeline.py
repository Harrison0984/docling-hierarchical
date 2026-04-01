from dataclasses import dataclass

from hierarchical.hierarchy_builder_metadata import HierarchyBuilderMetadata
from hierarchical.local_structure_groups import build_local_structure_groups
from hierarchical.numbering_anchors import build_numbering_anchors
from hierarchical.outline_anchors import build_outline_anchors
from hierarchical.outline_extractor import extract_outline
from hierarchical.types.document_block import DocumentBlock
from hierarchical.visual_anchors import build_visual_anchors


@dataclass(frozen=True)
class AnchorPipelineResult:
    toc_lines: list[str]
    outline_result: object
    outline_anchors: list[object]
    numbering_anchors: list[object]
    visual_anchors: list[object]
    local_structure_groups: list[object]


def build_anchor_pipeline(
    *,
    blocks: list[DocumentBlock],
    layout_classifications: dict[str, object],
    metadata_builder: HierarchyBuilderMetadata,
) -> AnchorPipelineResult:
    layout_blocks = {block.reference: block for block in blocks}
    toc_lines = [
        layout_blocks[reference].text
        for reference, classification in layout_classifications.items()
        if getattr(classification, "category", None) == "toc_line" and reference in layout_blocks
    ]
    outline_result = extract_outline(bookmarks=metadata_builder.toc, toc_lines=toc_lines)
    outline_anchors = build_outline_anchors(blocks, outline_result.entries)
    numbering_anchors = build_numbering_anchors(blocks)
    visual_anchors = build_visual_anchors(blocks)
    local_structure_groups = build_local_structure_groups(
        blocks=blocks,
        numbering_anchors=numbering_anchors,
        outline_anchors=outline_anchors,
        visual_anchors=visual_anchors,
    )
    return AnchorPipelineResult(
        toc_lines=toc_lines,
        outline_result=outline_result,
        outline_anchors=outline_anchors,
        numbering_anchors=numbering_anchors,
        visual_anchors=visual_anchors,
        local_structure_groups=local_structure_groups,
    )
