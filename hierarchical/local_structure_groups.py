from dataclasses import dataclass

from hierarchical.types.anchor import NumberingAnchor, OutlineAnchor, VisualAnchor
from hierarchical.types.document_block import DocumentBlock


@dataclass(frozen=True)
class LocalStructureGroup:
    parent_reference: str
    group_kind: str
    member_references: tuple[str, ...]
    expected_child_level: int
    resolve_as_heading: bool


def build_local_structure_groups(
    *,
    blocks: list[DocumentBlock],
    numbering_anchors: list[NumberingAnchor],
    outline_anchors: list[OutlineAnchor],
    visual_anchors: list[VisualAnchor],
) -> list[LocalStructureGroup]:
    numbering_by_ref = {anchor.reference: anchor for anchor in numbering_anchors}
    numbering_path_index = {
        (anchor.numbering_kind, anchor.numbering_path): anchor.reference
        for anchor in numbering_anchors
    }
    outline_refs = {anchor.reference for anchor in outline_anchors}
    visual_refs = {anchor.reference for anchor in visual_anchors}

    strong_anchor_refs = set(outline_refs) | set(visual_refs)
    strong_anchor_refs.update(
        anchor.reference
        for anchor in numbering_anchors
        if anchor.parent_reference is None and anchor.level_hint == 1
    )

    parent_context_ref: str | None = None
    groups: dict[tuple[str, str, str], list[str]] = {}
    group_meta: dict[tuple[str, str, str], tuple[int, bool]] = {}

    for block in sorted(blocks, key=lambda item: (item.page_no, item.reading_order, item.reference)):
        if block.reference in strong_anchor_refs:
            parent_context_ref = block.reference
            continue

        anchor = numbering_by_ref.get(block.reference)
        if anchor is None:
            continue

        parent_ref = anchor.parent_reference
        explicit_parent_ref = None
        if parent_ref is None and anchor.numbering_kind == "decimal" and len(anchor.numbering_path) >= 2:
            explicit_parent_ref = numbering_path_index.get((anchor.numbering_kind, anchor.numbering_path[:-1]))
            parent_ref = explicit_parent_ref

        parent_ref = parent_ref or parent_context_ref
        if parent_ref is None or parent_ref == anchor.reference:
            continue

        group_kind = anchor.numbering_kind
        prefix_key = ".".join(map(str, anchor.numbering_path[:-1])) if len(anchor.numbering_path) > 1 else "root"
        resolve_as_heading = explicit_parent_ref is not None and anchor.numbering_kind == "decimal"

        key = (parent_ref, group_kind, prefix_key)
        groups.setdefault(key, []).append(anchor.reference)
        group_meta[key] = (anchor.level_hint, resolve_as_heading)

    result: list[LocalStructureGroup] = []
    for (parent_ref, group_kind, prefix_key), member_refs in groups.items():
        if len(member_refs) < 2:
            continue
        expected_child_level, resolve_as_heading = group_meta[(parent_ref, group_kind, prefix_key)]
        result.append(
            LocalStructureGroup(
                parent_reference=parent_ref,
                group_kind=group_kind,
                member_references=tuple(member_refs),
                expected_child_level=max(expected_child_level, 1),
                resolve_as_heading=resolve_as_heading,
            )
        )
    return result
