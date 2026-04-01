from collections import defaultdict

from hierarchical.types.constraint import Constraint, ConstraintKind
from hierarchical.types.document_block import DocumentBlock


def solve_structure(*, blocks: list[DocumentBlock], constraints: list[Constraint]) -> dict[str, dict[str, object]]:
    blocks_by_ref = {block.reference: block for block in blocks}
    must_not = {constraint.reference for constraint in constraints if constraint.kind == ConstraintKind.MUST_NOT_BE_HEADING}
    must_list = {constraint.reference for constraint in constraints if constraint.kind == ConstraintKind.MUST_BE_LIST_ITEM}
    must_heading = {constraint.reference for constraint in constraints if constraint.kind == ConstraintKind.MUST_BE_HEADING}

    preferred_levels: dict[str, int] = {}
    for constraint in constraints:
        if constraint.kind == ConstraintKind.PREFER_LEVEL and constraint.level is not None:
            current = preferred_levels.get(constraint.reference)
            if current is None or constraint.level < current:
                preferred_levels[constraint.reference] = constraint.level

    for constraint in constraints:
        if constraint.kind != ConstraintKind.MUST_BE_SAME_LEVEL or constraint.target_reference is None:
            continue
        left = preferred_levels.get(constraint.reference)
        right = preferred_levels.get(constraint.target_reference)
        if left is None and right is None:
            continue
        level = left if left is not None else right
        if level is None:
            continue
        preferred_levels[constraint.reference] = level
        preferred_levels[constraint.target_reference] = level

    parent_prefs: dict[str, str] = {}
    for constraint in constraints:
        if constraint.kind == ConstraintKind.PREFER_PARENT and constraint.target_reference is not None:
            parent_prefs[constraint.reference] = constraint.target_reference
        if constraint.kind == ConstraintKind.MUST_BE_PARENT_OF and constraint.target_reference is not None:
            parent_prefs[constraint.target_reference] = constraint.reference

    solved: dict[str, dict[str, object]] = {}
    current_heading_ref: str | None = None
    current_heading_level = 0

    for block in sorted(blocks, key=lambda item: (item.page_no, item.reading_order, item.reference)):
        kind = block.source_kind
        level = None
        parent_ref = current_heading_ref
        root_parent = False
        if block.reference in must_list:
            kind = "ListItem"
        elif block.reference in must_not:
            kind = "TextItem" if kind == "SectionHeaderItem" else kind
        elif block.reference in must_heading:
            kind = "SectionHeaderItem"
            level = preferred_levels.get(block.reference, 1)
            parent_ref = parent_prefs.get(block.reference)
            if parent_ref == "#/body":
                level = max(level or 1, 1)
                root_parent = True
                parent_ref = None
            elif parent_ref and parent_ref in solved:
                parent_level = solved[parent_ref]["level"] or 0
                level = max(level or 1, parent_level + 1)
            elif level == 1:
                parent_ref = None
            current_heading_ref = block.reference
            current_heading_level = level or 1
        elif parent_ref is not None:
            parent_ref = current_heading_ref
            if kind == "SectionHeaderItem":
                kind = "TextItem"
                parent_ref = current_heading_ref
                level = None

        solved[block.reference] = {
            "kind": kind,
            "level": level,
            "parent_ref": parent_ref if kind != "SectionHeaderItem" else parent_ref,
            "root_parent": root_parent,
        }

        if kind == "SectionHeaderItem" and level is not None:
            current_heading_ref = block.reference
            current_heading_level = level

    return solved
