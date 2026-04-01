from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class RewriteActionKind(StrEnum):
    PROMOTE_TO_HEADING = "promote_to_heading"
    COERCE_TO_LIST = "coerce_to_list"
    DEMOTE_TO_TEXT = "demote_to_text"
    MOVE_TO_PARENT = "move_to_parent"
    REMOVE_BLOCK = "remove_block"
    PRESERVE = "preserve"


@dataclass(frozen=True)
class RewriteAction:
    reference: str
    kind: RewriteActionKind
    level: int | None = None
    target_parent_ref: str | None = None


@dataclass(frozen=True)
class RewritePlan:
    actions: list[RewriteAction]


def build_rewrite_plan(
    *,
    item_refs: list[str],
    current_item_kinds: dict[str, str],
    desired_structure: dict[str, dict[str, object]],
    repeated_invalid_refs: set[str],
) -> RewritePlan:
    actions: list[RewriteAction] = []

    for reference in item_refs:
        if reference in repeated_invalid_refs:
            actions.append(RewriteAction(reference=reference, kind=RewriteActionKind.REMOVE_BLOCK))
            continue

        desired = desired_structure.get(reference)
        if desired is None:
            actions.append(RewriteAction(reference=reference, kind=RewriteActionKind.PRESERVE))
            continue

        desired_kind = desired.get("kind")
        current_kind = current_item_kinds.get(reference)
        if desired_kind == "SectionHeaderItem" and current_kind != "SectionHeaderItem":
            actions.append(RewriteAction(reference=reference, kind=RewriteActionKind.PROMOTE_TO_HEADING))
        elif desired_kind == "ListItem" and current_kind != "ListItem":
            actions.append(RewriteAction(reference=reference, kind=RewriteActionKind.COERCE_TO_LIST))
        elif desired_kind == "TextItem" and current_kind == "SectionHeaderItem":
            actions.append(RewriteAction(reference=reference, kind=RewriteActionKind.DEMOTE_TO_TEXT))

        target_parent_ref = desired.get("parent_ref")
        if target_parent_ref is None and desired.get("root_parent") is True:
            target_parent_ref = "#/body"
        level = desired.get("level")
        if target_parent_ref is not None or level is not None:
            actions.append(
                RewriteAction(
                    reference=reference,
                    kind=RewriteActionKind.MOVE_TO_PARENT,
                    level=level if isinstance(level, int) else None,
                    target_parent_ref=target_parent_ref if isinstance(target_parent_ref, str) else None,
                )
            )

    return RewritePlan(actions=actions)
