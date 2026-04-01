from docling.datamodel.document import ConversionResult
from docling_core.types.doc.document import (
    DocItem,
    DocItemLabel,
    DoclingDocument,
    ListItem,
    RefItem,
    SectionHeaderItem,
    TextItem,
)

from hierarchical.cleanup import detect_repeated_invalid_refs, merge_orphan_marker_list_items_in_doc, normalize_list_item_content
from hierarchical.rewrite_plan import RewriteActionKind, build_rewrite_plan


class ItemNotRegisteredAsChildException(Exception):
    def __init__(self, item):
        super().__init__(f"The item {item} does not seem to be registered as a child of its parent node!")


class ItemInconsitencyException(Exception):
    pass


def set_item_in_doc(doc: DoclingDocument, item: DocItem) -> None:
    _, path, index_str = item.self_ref.split("/")
    index = int(index_str)
    doc.__getattribute__(path)[index] = item


def detach_item_from_parent(doc: DoclingDocument, item: DocItem) -> None:
    if item.parent is None:
        return
    parent = item.parent.resolve(doc)
    item_i = [i for i, c in enumerate(parent.children) if c.cref == item.self_ref]
    if item_i:
        parent.children.pop(item_i[0])


def apply_rewrite_plan(
    *,
    result: ConversionResult,
    doc: DoclingDocument,
    desired_structure: dict[str, dict[str, object]],
    layout_invalid_refs: set[str],
) -> None:
    item_refs = [item.self_ref for item, _ in result.document.iterate_items(with_groups=True)]
    current_item_kinds = {
        item.self_ref: type(item).__name__
        for item, _ in result.document.iterate_items(with_groups=True)
    }
    repeated_invalid_refs = detect_repeated_invalid_refs(result)
    plan = build_rewrite_plan(
        item_refs=item_refs,
        current_item_kinds=current_item_kinds,
        desired_structure=desired_structure,
        repeated_invalid_refs=repeated_invalid_refs | layout_invalid_refs,
    )
    actions_by_ref: dict[str, list] = {}
    for action in plan.actions:
        actions_by_ref.setdefault(action.reference, []).append(action)

    for item, _ in list(result.document.iterate_items(with_groups=True)):
        actions = actions_by_ref.get(item.self_ref, [])
        if any(action.kind == RewriteActionKind.REMOVE_BLOCK for action in actions):
            continue

        current_item = item
        if any(action.kind == RewriteActionKind.COERCE_TO_LIST for action in actions) and not isinstance(current_item, ListItem):
            if not isinstance(current_item, (TextItem, SectionHeaderItem)):
                raise ItemInconsitencyException()
            list_item_data = {
                k: v
                for k, v in current_item.model_dump().items()
                if k not in {"label", "orig", "text", "enumerated", "marker"} and k in ListItem.model_fields
            }
            text_value = getattr(current_item, "text", None)
            list_item = ListItem(
                label=DocItemLabel.LIST_ITEM,
                orig=text_value or "",
                text=text_value or "",
                enumerated=False,
                marker="-",
                **list_item_data,
            )
            set_item_in_doc(doc, list_item)
            current_item = list_item

        desired = desired_structure.get(current_item.self_ref, {})
        if desired.get("kind") == "ListItem" and isinstance(current_item, ListItem):
            normalized_text, normalized_orig, enumerated, marker = normalize_list_item_content(
                current_item.text,
                getattr(current_item, "orig", None),
            )
            current_item.text = normalized_text
            current_item.orig = normalized_orig
            current_item.enumerated = enumerated
            current_item.marker = marker

        if any(action.kind == RewriteActionKind.DEMOTE_TO_TEXT for action in actions) and isinstance(current_item, SectionHeaderItem):
            text_item = TextItem(
                label=DocItemLabel.TEXT,
                **{k: v for k, v in current_item.model_dump().items() if k != "label" and k in TextItem.model_fields},
            )
            set_item_in_doc(doc, text_item)
            current_item = text_item

        if any(action.kind == RewriteActionKind.PROMOTE_TO_HEADING for action in actions) and not isinstance(current_item, SectionHeaderItem):
            if not isinstance(current_item, (TextItem, ListItem)):
                raise ItemInconsitencyException()
            header_item = SectionHeaderItem(
                **{k: v for k, v in current_item.model_dump().items() if k != "label" and k in SectionHeaderItem.model_fields}
            )
            if isinstance(current_item, ListItem):
                header_item.text = header_item.orig
            set_item_in_doc(doc, header_item)
            current_item = header_item

        for action in actions:
            if action.kind != RewriteActionKind.MOVE_TO_PARENT:
                continue
            if isinstance(current_item, SectionHeaderItem) and action.level is not None:
                current_item.level = action.level
            if action.target_parent_ref is None:
                continue
            if current_item.parent is None:
                raise ItemNotRegisteredAsChildException(current_item)
            old_parent = current_item.parent.resolve(doc)
            new_parent = RefItem(cref=action.target_parent_ref).resolve(doc)
            if old_parent.self_ref == new_parent.self_ref:
                continue
            item_i = [i for i, c in enumerate(old_parent.children) if c.cref == current_item.self_ref]
            if not item_i:
                raise ItemNotRegisteredAsChildException(current_item)
            child_ref = old_parent.children.pop(item_i[0])
            current_item.parent = RefItem(cref=action.target_parent_ref)
            new_parent.children.append(child_ref)

    merged_invalid_refs = merge_orphan_marker_list_items_in_doc(doc)
    for item, _ in list(result.document.iterate_items(with_groups=True)):
        if any(action.kind == RewriteActionKind.REMOVE_BLOCK for action in actions_by_ref.get(item.self_ref, [])):
            detach_item_from_parent(doc, item)
        if item.self_ref in merged_invalid_refs:
            detach_item_from_parent(doc, item)
