from collections import defaultdict

from hierarchical.local_structure_groups import LocalStructureGroup, build_local_structure_groups
from hierarchical.numbering_anchors import _looks_like_non_structural_code
from hierarchical.types.anchor import NumberingAnchor, OutlineAnchor, VisualAnchor
from hierarchical.types.constraint import Constraint, ConstraintKind
from hierarchical.types.document_block import DocumentBlock


def build_constraints(
    *,
    blocks: list[DocumentBlock],
    outline_anchors: list[OutlineAnchor],
    numbering_anchors: list[NumberingAnchor],
    visual_anchors: list[VisualAnchor],
    layout_classifications: dict[str, object],
    local_structure_groups: list[LocalStructureGroup] | None = None,
) -> list[Constraint]:
    constraints: list[Constraint] = []
    by_ref = {block.reference: block for block in blocks}
    block_order = {
        block.reference: (block.page_no, block.reading_order, block.reference)
        for block in blocks
    }
    outline_refs = {anchor.reference for anchor in outline_anchors}
    if local_structure_groups is None:
        local_structure_groups = build_local_structure_groups(
            blocks=blocks,
            numbering_anchors=numbering_anchors,
            outline_anchors=outline_anchors,
            visual_anchors=visual_anchors,
        )

    for anchor in outline_anchors:
        constraints.append(Constraint(kind=ConstraintKind.MUST_BE_HEADING, reference=anchor.reference, confidence=anchor.confidence))
        constraints.append(Constraint(kind=ConstraintKind.PREFER_LEVEL, reference=anchor.reference, level=anchor.level_hint, confidence=anchor.confidence))
        if anchor.level_hint == 1:
            constraints.append(
                Constraint(
                    kind=ConstraintKind.PREFER_PARENT,
                    reference=anchor.reference,
                    target_reference="#/body",
                    confidence=anchor.confidence,
                )
            )

    outline_by_level: dict[int, list[str]] = defaultdict(list)
    for anchor in outline_anchors:
        outline_by_level[anchor.level_hint].append(anchor.reference)
    for refs in outline_by_level.values():
        if len(refs) < 2:
            continue
        first = refs[0]
        for other in refs[1:]:
            constraints.append(Constraint(kind=ConstraintKind.MUST_BE_SAME_LEVEL, reference=first, target_reference=other, confidence=0.95))

    numbering_sorted = sorted(numbering_anchors, key=lambda anchor: (anchor.numbering_kind, anchor.numbering_path, anchor.reference))
    numbering_by_ref = {anchor.reference: anchor for anchor in numbering_sorted}
    top_level_decimal_counts: dict[tuple[int | str, ...], int] = defaultdict(int)
    for anchor in numbering_sorted:
        if anchor.numbering_kind == "decimal" and len(anchor.numbering_path) == 1:
            top_level_decimal_counts[anchor.numbering_path] += 1
    for anchor in numbering_sorted:
        parent_anchor = numbering_by_ref.get(anchor.parent_reference) if anchor.parent_reference is not None else None
        is_local_list = False
        if anchor.reference not in outline_refs and anchor.parent_reference is not None:
            if anchor.numbering_kind == "step":
                is_local_list = True
            elif anchor.numbering_kind == "decimal" and (parent_anchor is None or parent_anchor.numbering_kind != "chinese"):
                is_local_list = True
        if (
            is_local_list
            and anchor.numbering_kind == "decimal"
            and len(anchor.numbering_path) == 1
            and top_level_decimal_counts.get(anchor.numbering_path, 0) > 1
        ):
            is_local_list = False

        if is_local_list:
            constraints.append(Constraint(kind=ConstraintKind.MUST_NOT_BE_HEADING, reference=anchor.reference, confidence=anchor.confidence))
            continue

        constraints.append(Constraint(kind=ConstraintKind.MUST_BE_HEADING, reference=anchor.reference, confidence=anchor.confidence))
        constraints.append(Constraint(kind=ConstraintKind.PREFER_LEVEL, reference=anchor.reference, level=anchor.level_hint, confidence=anchor.confidence))
        if anchor.parent_reference is None and anchor.level_hint == 1:
            constraints.append(
                Constraint(
                    kind=ConstraintKind.PREFER_PARENT,
                    reference=anchor.reference,
                    target_reference="#/body",
                    confidence=anchor.confidence,
                )
            )
        if anchor.parent_reference is not None:
            constraints.append(
                Constraint(
                    kind=ConstraintKind.MUST_BE_PARENT_OF,
                    reference=anchor.parent_reference,
                    target_reference=anchor.reference,
                    confidence=anchor.confidence,
                )
            )
            constraints.append(
                Constraint(
                    kind=ConstraintKind.PREFER_PARENT,
                    reference=anchor.reference,
                    target_reference=anchor.parent_reference,
                    confidence=anchor.confidence,
                )
            )
            continue
        if len(anchor.numbering_path) <= 1:
            continue
        parent_path = anchor.numbering_path[:-1]
        for candidate in numbering_sorted:
            if candidate.reference == anchor.reference:
                continue
            if candidate.numbering_kind != anchor.numbering_kind:
                continue
            if candidate.numbering_path == parent_path:
                constraints.append(
                    Constraint(
                        kind=ConstraintKind.MUST_BE_PARENT_OF,
                        reference=candidate.reference,
                        target_reference=anchor.reference,
                        confidence=0.95,
                    )
                )
                constraints.append(
                    Constraint(
                        kind=ConstraintKind.PREFER_PARENT,
                        reference=anchor.reference,
                        target_reference=candidate.reference,
                        confidence=0.95,
                    )
                )
                break

    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for anchor in numbering_sorted:
        groups[(anchor.numbering_kind, anchor.group_id)].append(anchor.reference)
    for refs in groups.values():
        if len(refs) < 2:
            continue
        first = refs[0]
        for other in refs[1:]:
            constraints.append(Constraint(kind=ConstraintKind.MUST_BE_SAME_LEVEL, reference=first, target_reference=other, confidence=0.9))

    same_top_level_decimal_groups: dict[tuple[int | str, ...], list[NumberingAnchor]] = defaultdict(list)
    for anchor in numbering_sorted:
        if anchor.numbering_kind != "decimal":
            continue
        if len(anchor.numbering_path) != 1:
            continue
        category = getattr(layout_classifications.get(anchor.reference), "category", None)
        if category in {"toc_line", "table_or_form", "caption", "contact_or_brand"}:
            continue
        same_top_level_decimal_groups[anchor.numbering_path].append(anchor)
    for group in same_top_level_decimal_groups.values():
        if len(group) < 2:
            continue
        ordered_group = sorted(group, key=lambda anchor: block_order.get(anchor.reference, (10**9, 10**9, anchor.reference)))
        primary = ordered_group[0]
        constraints.append(
            Constraint(
                kind=ConstraintKind.PREFER_LEVEL,
                reference=primary.reference,
                level=1,
                confidence=0.99,
            )
        )
        constraints.append(
            Constraint(
                kind=ConstraintKind.PREFER_PARENT,
                reference=primary.reference,
                target_reference="#/body",
                confidence=0.99,
            )
        )
        for variant in ordered_group[1:]:
            constraints.append(
                Constraint(
                    kind=ConstraintKind.MUST_BE_PARENT_OF,
                    reference=primary.reference,
                    target_reference=variant.reference,
                    confidence=0.99,
                )
            )
            constraints.append(
                Constraint(
                    kind=ConstraintKind.PREFER_PARENT,
                    reference=variant.reference,
                    target_reference=primary.reference,
                    confidence=0.99,
                )
            )

    for anchor in visual_anchors:
        if anchor.reference in numbering_by_ref or any(outline.reference == anchor.reference for outline in outline_anchors):
            continue
        constraints.append(Constraint(kind=ConstraintKind.PREFER_LEVEL, reference=anchor.reference, level=anchor.level_hint, confidence=anchor.confidence))

    visual_refs = {anchor.reference for anchor in visual_anchors}
    for group in local_structure_groups or []:
        first = group.member_references[0]
        for other in group.member_references[1:]:
            constraints.append(Constraint(kind=ConstraintKind.MUST_BE_SAME_LEVEL, reference=first, target_reference=other, confidence=0.95))
        if group.resolve_as_heading:
            for reference in group.member_references:
                constraints.append(Constraint(kind=ConstraintKind.MUST_BE_HEADING, reference=reference, confidence=0.9))
                constraints.append(
                    Constraint(
                        kind=ConstraintKind.PREFER_LEVEL,
                        reference=reference,
                        level=group.expected_child_level,
                        confidence=0.9,
                    )
                )
                constraints.append(
                    Constraint(
                        kind=ConstraintKind.PREFER_PARENT,
                        reference=reference,
                        target_reference=group.parent_reference,
                        confidence=0.9,
                    )
                )
            continue

        for reference in group.member_references:
            if reference in outline_refs or reference in visual_refs:
                continue
            numbering_anchor = numbering_by_ref.get(reference)
            if (
                numbering_anchor is not None
                and numbering_anchor.numbering_kind == "decimal"
                and len(numbering_anchor.numbering_path) == 1
                and top_level_decimal_counts.get(numbering_anchor.numbering_path, 0) > 1
            ):
                continue
            constraints.append(Constraint(kind=ConstraintKind.MUST_BE_LIST_ITEM, reference=reference, confidence=0.98))
            constraints.append(Constraint(kind=ConstraintKind.MUST_NOT_BE_HEADING, reference=reference, confidence=0.98))

    constrained_non_heading_refs: set[str] = set()
    for reference, classification in layout_classifications.items():
        category = getattr(classification, "category", None)
        block = by_ref.get(reference)
        if category in {"toc_line", "table_or_form", "caption", "contact_or_brand"}:
            constraints.append(Constraint(kind=ConstraintKind.MUST_NOT_BE_HEADING, reference=reference, confidence=1.0))
            constrained_non_heading_refs.add(reference)
            continue
        if block is not None and _looks_like_non_structural_code(block.text):
            constraints.append(Constraint(kind=ConstraintKind.MUST_NOT_BE_HEADING, reference=reference, confidence=1.0))
            constrained_non_heading_refs.add(reference)

    for block in blocks:
        if block.reference in constrained_non_heading_refs:
            continue
        if _looks_like_non_structural_code(block.text):
            constraints.append(Constraint(kind=ConstraintKind.MUST_NOT_BE_HEADING, reference=block.reference, confidence=1.0))

    return constraints
