from functools import cached_property
from io import BytesIO
from pathlib import PurePath
import re
from typing import Optional, Union

from docling.datamodel.base_models import DocumentStream
from docling.datamodel.document import ConversionResult
from docling_core.types.doc.document import (
    DoclingDocument,
    ListItem,
    SectionHeaderItem,
    TextItem,
)

from hierarchical import cleanup as cleanup_mod
from hierarchical.anchor_pipeline import build_anchor_pipeline
from hierarchical.block_classifier import BlockClassification, classify_blocks
from hierarchical.constraint_pipeline import build_constraint_pipeline
from hierarchical import doc_rewriter as doc_rewriter_mod
from hierarchical.heading_groups import (
    HeadingGroupMember,
    extract_group_key,
    extract_numbering_prefix,
    extract_step_prefix,
    resolve_heading_groups,
)
from hierarchical.hierarchy_builder import create_toc
from hierarchical.hierarchy_builder_metadata import HierarchyBuilderMetadata
from hierarchical.layout_classifier import LayoutClassification, classify_layout_blocks
from hierarchical.parsers import infer_header_level_letter, infer_header_level_numerical, infer_header_level_roman
from hierarchical.rewrite_plan import build_rewrite_plan
from hierarchical.types.document_block import DocumentBlock
from hierarchical.types.hierarchical_header import HierarchicalHeader


class DoclingResultNotReadyException(Exception):
    def __init__(self) -> None:
        super().__init__("It seems that the docling result has not been filled / is not ready for postprocessing.")


def score_body_text(text: str) -> float:
    normalized = " ".join(text.split()).strip()
    if not normalized:
        return 0.0

    lowered = normalized.lower()
    stripped = _strip_heading_prefix(normalized).lower()
    working = stripped or lowered

    instruction_verbs = (
        "make",
        "press",
        "connect",
        "remove",
        "verify",
        "select",
        "ensure",
        "assemble",
        "adjust",
        "mount",
        "prepare",
        "install",
        "turn",
        "keep",
        "enter",
        "consult",
        "check",
        "notify",
        "replace",
        "lock",
        "unlock",
        "choose",
        "use",
        "push",
        "screw",
        "tighten",
        "apply",
        "attach",
        "lift",
        "place",
        "cut",
        "clean",
    )

    word_count = len(normalized.split())
    punctuation_count = sum(normalized.count(symbol) for symbol in (",", ";", ":"))
    sentence_like = normalized.endswith(".") or punctuation_count >= 2
    starts_with_instruction = any(working.startswith(f"{verb} ") for verb in instruction_verbs)
    starts_with_adverbial_instruction = bool(
        re.match(
            r"^(?:regularly|carefully|firmly|slowly|gently|securely)\s+"
            r"(?:make|press|connect|remove|verify|select|ensure|assemble|adjust|mount|prepare|install|turn|keep|"
            r"enter|consult|check|notify|replace|lock|unlock|choose|use|push|screw|tighten|apply|attach|lift|place|cut|clean)\b",
            working,
        )
    )
    contains_modal_explanation = any(token in lowered for token in (" should ", " must ", " can ", " will ", " when "))
    contains_ui_reference = bool(re.search(r"\bno\.\d+\b|\bbutton\b|\btrigger\b|\bterminal\b", lowered))
    has_sentence_subject = bool(
        re.match(
            r"^(?:the|this|these|those|all|an?|electrical|mechanical|product|machine)\b.+\b"
            r"(?:is|are|was|were|has|have|had|contains?|includes?|incorporates?|provides?|requires?|allows?|uses?|remains?)\b",
            working,
        )
    )

    score = 0.0
    if starts_with_instruction or starts_with_adverbial_instruction:
        score += 1.5
    if contains_modal_explanation and word_count >= 8:
        score += 1.5
    if has_sentence_subject and word_count >= 8:
        score += 1.25
    if contains_ui_reference and sentence_like:
        score += 1.0
    if punctuation_count >= 1 and word_count >= 8:
        score += 1.0
    if sentence_like and word_count >= 10:
        score += 1.0
    if re.search(r"\b(?:during|before|after|until|while|using)\b", lowered) and word_count >= 8:
        score += 0.5
    return score


def is_probable_heading_text(text: str) -> bool:
    normalized = " ".join(text.split()).strip()
    if not normalized:
        return False

    lowered = normalized.lower()
    stripped = _strip_heading_prefix(normalized).lower()
    working = stripped or lowered

    heading_keywords = (
        "introduction",
        "description",
        "installation",
        "overview",
        "ordering information",
        "functional description",
        "special attention items",
        "warranty",
        "web resources",
        "receipt notice",
        "operation process",
        "product maintenance",
        "general warning",
        "components",
        "conclusion",
    )

    word_count = len(normalized.split())
    sentence_like = normalized.endswith(".") or any(symbol in normalized for symbol in (",", ";", ":"))

    if any(keyword in lowered for keyword in heading_keywords) and word_count <= 8 and not sentence_like:
        return True

    if score_body_text(text) >= 1.0:
        return False

    return True


def score_heading_text(text: str) -> float:
    return 1.0 if is_probable_heading_text(text) else 0.0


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
    return cleanup_mod.normalize_list_item_content(text, orig)


def merge_orphan_marker_list_items(entries: list[dict[str, object]]) -> list[dict[str, object]]:
    return cleanup_mod.merge_orphan_marker_list_items(entries)


def _extract_candidate_group_key(text: str) -> tuple[str, tuple[int, ...] | None] | None:
    return extract_group_key(text)


def is_probable_heading_candidate(text: str, sibling_texts: list[str] | None = None) -> bool:
    base_result = is_probable_heading_text(text)
    if not sibling_texts:
        return base_result

    group_key = _extract_candidate_group_key(text)
    if group_key is None:
        return base_result

    group_members = [
        HeadingGroupMember(
            reference=f"candidate-{index}",
            text=sibling_text,
            base_score=score_heading_text(sibling_text),
            body_score=score_body_text(sibling_text),
        )
        for index, sibling_text in enumerate(sibling_texts)
        if _extract_candidate_group_key(sibling_text) == group_key
    ]
    if len(group_members) < 3:
        return base_result
    current_member = HeadingGroupMember(
        reference="current",
        text=text,
        base_score=score_heading_text(text),
        body_score=score_body_text(text),
    )
    decisions = resolve_heading_groups([*group_members, current_member])
    return decisions["current"].resolve_as_heading


def score_heading_candidate_text(text: str, sibling_texts: list[str] | None = None) -> float:
    return 1.0 if is_probable_heading_candidate(text, sibling_texts) else 0.0


def flatten_hierarchy_tree(node: HierarchicalHeader, parent_level: int = 0) -> list[tuple[HierarchicalHeader, int]]:
    children = []
    for c in node.children:
        if c.doc_ref is None:
            children.extend(flatten_hierarchy_tree(c, parent_level))
            continue
        this_level = parent_level + 1
        children.append((c, this_level))
        children.extend(flatten_hierarchy_tree(c, this_level))
    return children


def build_hierarchy_index(root: HierarchicalHeader) -> dict[str, tuple[HierarchicalHeader, int, str | None]]:
    index: dict[str, tuple[HierarchicalHeader, int, str | None]] = {}

    def visit(node: HierarchicalHeader, parent_ref: str | None = None, parent_level: int = 0) -> None:
        for child in node.children:
            if child.doc_ref is None:
                visit(child, parent_ref=parent_ref, parent_level=parent_level)
                continue
            this_level = parent_level + 1
            index[child.doc_ref] = (child, this_level, parent_ref)
            visit(child, parent_ref=child.doc_ref, parent_level=this_level)

    visit(root)
    return index


def _normalize_outline_key(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


def _strip_outline_numbering(text: str) -> str:
    return re.sub(
        r"^\s*(?:step\s+\d+|[一二三四五六七八九十百千]+、|\d+(?:\.\d+)*|[A-Z]|[IVXLCDM]+)[.)]?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )


def build_outline_index_from_entries(
    headings: list[dict],
    entries: list,
) -> dict[str, tuple[HierarchicalHeader, int, str | None]]:
    headings_by_ref = {
        heading["reference"]: heading for heading in headings if heading.get("reference") and heading.get("text")
    }
    heading_keys = {
        reference: (
            _normalize_outline_key(heading["text"]),
            _normalize_outline_key(_strip_outline_numbering(heading["text"])),
        )
        for reference, heading in headings_by_ref.items()
    }

    used_refs: set[str] = set()
    matched_entries: list[tuple[str, object]] = []
    for entry in sorted(entries, key=lambda item: (item.page_no, item.level_hint, item.source, item.title)):
        entry_key = _normalize_outline_key(entry.title)
        entry_text_key = _normalize_outline_key(_strip_outline_numbering(entry.title))
        best_ref = None
        for reference, (heading_key, heading_text_key) in heading_keys.items():
            if reference in used_refs:
                continue
            if (
                heading_key == entry_key
                or heading_key.startswith(entry_key)
                or entry_key.startswith(heading_key)
                or (entry_text_key and heading_text_key == entry_text_key)
            ):
                best_ref = reference
                break
        if best_ref is None:
            continue
        used_refs.add(best_ref)
        matched_entries.append((best_ref, entry))

    outline_index: dict[str, tuple[HierarchicalHeader, int, str | None]] = {}
    stack: list[tuple[int, str]] = []
    for reference, entry in matched_entries:
        while stack and stack[-1][0] >= entry.level_hint:
            stack.pop()
        parent_ref = stack[-1][1] if stack else None
        header = HierarchicalHeader(doc_ref=reference, text=headings_by_ref[reference]["text"])
        outline_index[reference] = (header, entry.level_hint, parent_ref)
        stack.append((entry.level_hint, reference))
    return outline_index


def is_anchor_supported_heading_candidate(
    *,
    text: str,
    reference: str,
    block: DocumentBlock | None,
    outline_refs: set[str],
    median_font_size: float | None = None,
) -> bool:
    if extract_numbering_prefix(text) is not None or extract_step_prefix(text) is not None:
        return True
    if reference in outline_refs:
        return True
    if block is None:
        return False
    if block.page_region != "top":
        return False

    indent = block.indent if block.indent is not None else 0.0
    prominent_font = False
    if median_font_size and median_font_size > 0:
        prominent_font = block.font_size >= median_font_size * 1.2
    elif block.font_size > 12:
        prominent_font = True

    if indent > 12.0:
        return False
    if prominent_font:
        return True
    return block.source_kind == "SectionHeaderItem"


class ResultPostprocessor:
    def __init__(
        self,
        result: ConversionResult,
        source: Optional[Union[PurePath, str, DocumentStream, BytesIO]] = None,
        raise_on_error: bool = False,
    ):
        self.result = result
        self.source = source
        self.raise_on_error = raise_on_error

    @cached_property
    def has_hierarchy_levels(self) -> bool:
        levels = set()
        for _, level in self.result.document.iterate_items():
            levels.add(level)

        return len(levels) > 1

    def extract_blocks(self) -> list[DocumentBlock]:
        blocks: list[DocumentBlock] = []
        page_first_left: dict[int, float] = {}
        page_first_top: dict[int, float] = {}
        page_last_top: dict[int, float] = {}
        raw_items = list(self.result.document.iterate_items())
        for item, _ in raw_items:
            if not isinstance(item, (SectionHeaderItem, TextItem, ListItem)) or not item.prov:
                continue
            prov = item.prov[0]
            page_first_left.setdefault(prov.page_no, prov.bbox.l)
            page_first_left[prov.page_no] = min(page_first_left[prov.page_no], prov.bbox.l)
            page_first_top.setdefault(prov.page_no, prov.bbox.t)
            page_first_top[prov.page_no] = min(page_first_top[prov.page_no], prov.bbox.t)
            page_last_top.setdefault(prov.page_no, prov.bbox.t)
            page_last_top[prov.page_no] = max(page_last_top[prov.page_no], prov.bbox.t)

        for reading_order, (item, _) in enumerate(raw_items):
            if not isinstance(item, (SectionHeaderItem, TextItem, ListItem)):
                continue
            text = item.orig if isinstance(item, ListItem) and getattr(item, "orig", None) else item.text
            if not text or not item.prov:
                continue
            prov = item.prov[0]
            numbering_path = extract_numbering_prefix(text)
            numbering_kind = "decimal" if numbering_path else None
            page_region = self._compute_page_region(
                top=prov.bbox.t,
                page_first_top=page_first_top.get(prov.page_no, prov.bbox.t),
                page_last_top=page_last_top.get(prov.page_no, prov.bbox.t),
            )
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
                    reading_order=reading_order,
                    font_weight=None,
                    font_family=None,
                    indent=prov.bbox.l - page_first_left.get(prov.page_no, prov.bbox.l),
                    line_gap_before=None,
                    line_gap_after=None,
                    page_region=page_region,
                    numbering_kind=numbering_kind,
                    numbering_path=numbering_path,
                    numbering_group_key=f"{numbering_kind}:{'.'.join(map(str, numbering_path))}" if numbering_path else None,
                )
            )
        return blocks

    @staticmethod
    def _compute_page_region(*, top: float, page_first_top: float, page_last_top: float) -> str:
        if top <= (page_first_top + 60):
            return "top"
        if top >= (page_last_top - 60):
            return "bottom"
        return "middle"

    def classify_blocks(self) -> dict[str, BlockClassification]:
        return classify_blocks(self.extract_blocks())

    def classify_layout_blocks(self) -> dict[str, LayoutClassification]:
        return classify_layout_blocks(self.extract_blocks())

    def _heading_candidate_decisions(self, outline_refs: set[str] | None = None) -> dict[str, bool]:
        outline_refs = outline_refs or set()
        classifications = self.classify_blocks()
        layout_classifications = self.classify_layout_blocks()
        blocks_by_ref = {block.reference: block for block in self.extract_blocks()}
        font_sizes = [block.font_size for block in blocks_by_ref.values() if block.font_size > 0]
        median_font_size = sorted(font_sizes)[len(font_sizes) // 2] if font_sizes else 0.0

        members: list[HeadingGroupMember] = []
        for item, _ in self.result.document.iterate_items():
            if not isinstance(item, (SectionHeaderItem, ListItem, TextItem)):
                continue

            text = self._candidate_text(item)
            if not text:
                continue

            classification = classifications.get(item.self_ref)
            layout_classification = layout_classifications.get(item.self_ref)
            if layout_classification is not None and layout_classification.category in {
                "toc_line",
                "table_or_form",
                "caption",
                "contact_or_brand",
            }:
                continue

            block = blocks_by_ref.get(item.self_ref)

            if not is_anchor_supported_heading_candidate(
                text=text,
                reference=item.self_ref,
                block=block,
                outline_refs=outline_refs,
                median_font_size=median_font_size,
            ):
                continue

            style_score = 0.0
            if classification is not None and classification.category == "heading_candidate":
                style_score = max(style_score, 0.25)
            if isinstance(item, SectionHeaderItem) and block is not None and median_font_size and block.font_size >= median_font_size * 1.25:
                style_score = max(style_score, 1.25)

            members.append(
                HeadingGroupMember(
                    reference=item.self_ref,
                    text=text,
                    base_score=score_heading_text(text),
                    style_score=style_score,
                    body_score=score_body_text(text),
                )
            )

        return {reference: decision.resolve_as_heading for reference, decision in resolve_heading_groups(members).items()}

    @staticmethod
    def _candidate_text(item: SectionHeaderItem | ListItem | TextItem) -> str:
        if isinstance(item, ListItem):
            return (item.orig if hasattr(item, "orig") and item.orig else item.text).strip()
        return item.text.strip()

    def _is_heading_candidate_item(
        self,
        item: SectionHeaderItem | ListItem | TextItem,
        heading_decisions: dict[str, bool],
        outline_refs: set[str] | None = None,
    ) -> tuple[bool, str]:
        outline_refs = outline_refs or set()
        text = self._candidate_text(item)
        if not text:
            return False, text

        layout_classification = self.classify_layout_blocks().get(item.self_ref)
        if layout_classification is not None and layout_classification.category in {
            "toc_line",
            "table_or_form",
            "caption",
            "contact_or_brand",
        }:
            return False, text

        blocks_by_ref = {block.reference: block for block in self.extract_blocks()}
        font_sizes = [block.font_size for block in blocks_by_ref.values() if block.font_size > 0]
        median_font_size = sorted(font_sizes)[len(font_sizes) // 2] if font_sizes else 0.0
        if not is_anchor_supported_heading_candidate(
            text=text,
            reference=item.self_ref,
            block=blocks_by_ref.get(item.self_ref),
            outline_refs=outline_refs,
            median_font_size=median_font_size,
        ):
            return False, text

        if item.self_ref in heading_decisions:
            return heading_decisions[item.self_ref], text
        return score_heading_text(text) > 0.0, text

    def _get_headers_result(self, outline_refs: set[str] | None = None) -> list[dict]:
        heading_decisions = self._heading_candidate_decisions(outline_refs=outline_refs)

        items: list[dict] = []
        for item, _ in self.result.document.iterate_items():
            if not isinstance(item, (SectionHeaderItem, ListItem, TextItem)):
                continue
            keep_item, text_to_use = self._is_heading_candidate_item(item, heading_decisions, outline_refs=outline_refs)
            if not keep_item:
                continue
            # item is now guaranteed to be a relevant header

            prov = item.prov[0]

            # For ListItems/TextItems, we can't match clusters, so add them directly
            if isinstance(item, (ListItem, TextItem)):
                items.append({
                    "text": " ".join(text_to_use.split("\n")),
                    "font_size": prov.bbox.height,
                    "is_bold": False,
                    "is_italic": False,
                    "top_left": prov.bbox.t,
                    "text_direction:": None,
                    "font": "",
                    "reference": item.self_ref,
                })
                continue

            page = self.result.pages[prov.page_no - 1]
            if page.predictions.layout is None:
                return items
            for cluster in page.predictions.layout.clusters:
                if not cluster or cluster.label != "section_header":
                    continue
                first_cell = cluster.cells[0]
                if page.size is None:
                    raise DoclingResultNotReadyException()
                if (
                    prov.bbox.intersection_area_with(
                        first_cell.rect.to_bounding_box().to_bottom_left_origin(page_height=page.size.height)
                    )
                    == first_cell.rect.to_bounding_box().area()
                ):
                    font_split = first_cell.font_name.split("-") if hasattr(first_cell, "font_name") else [""]
                    items.append({
                        "text": " ".join([cell.text for cell in cluster.cells]),
                        "font_size": first_cell.rect.height,
                        "is_bold": "Bold" in font_split[1] if len(font_split) > 1 else False,
                        "is_italic": "Italic" in font_split[1] if len(font_split) > 1 else False,
                        "top_left": first_cell.rect.r_y0,
                        "text_direction:": first_cell.text_direction,
                        "font": font_split[0],
                        "reference": item.self_ref,
                    })
                    break
        return items

    def _get_headers_document(self, outline_refs: set[str] | None = None) -> list[dict]:
        heading_decisions = self._heading_candidate_decisions(outline_refs=outline_refs)

        items = []
        for item, _ in self.result.document.iterate_items():
            if not isinstance(item, (SectionHeaderItem, ListItem, TextItem)):
                continue
            keep_item, text_to_use = self._is_heading_candidate_item(item, heading_decisions, outline_refs=outline_refs)
            if not keep_item:
                continue
            # item is now guaranteed to be a relevant header

            prov = item.prov[0]
            items.append({
                "text": " ".join(text_to_use.split("\n")),
                "font_size": prov.bbox.height,
                "is_bold": False,
                "is_italic": False,
                "top_left": prov.bbox.t,
                "text_direction:": None,
                "font": "",
                "reference": item.self_ref,
            })
        return items

    def get_headers(self, outline_refs: set[str] | None = None) -> list[dict]:
        items = self._get_headers_result(outline_refs=outline_refs)
        by_ref = {item["reference"]: item for item in items if item.get("reference")}
        for item in self._get_headers_document(outline_refs=outline_refs):
            if item.get("reference") not in by_ref:
                items.append(item)
        return items

    def _build_desired_structure(
        self,
        *,
        by_ref: dict[str, tuple[HierarchicalHeader, int, str | None]],
        filtered_section_header_refs: set[str],
        header_correction: bool,
        current_root: HierarchicalHeader,
    ) -> dict[str, dict[str, object]]:
        desired_structure: dict[str, dict[str, object]] = {}
        current_header = current_root
        current_level = 0

        for item, _ in self.result.document.iterate_items(with_groups=True):
            should_demote_filtered_header = (
                isinstance(item, SectionHeaderItem)
                and item.self_ref in filtered_section_header_refs
                and item.self_ref not in by_ref
            )

            desired_kind = type(item).__name__
            level = None
            parent_ref = None
            if item.self_ref in by_ref:
                _, level, parent_ref = by_ref[item.self_ref]
                desired_kind = "SectionHeaderItem"
                current_header = by_ref[item.self_ref][0]
                current_level = level
            else:
                if isinstance(item, SectionHeaderItem) and (header_correction or should_demote_filtered_header):
                    desired_kind = "TextItem"
                if current_header.doc_ref is not None:
                    parent_ref = current_header.doc_ref
                    if desired_kind == "SectionHeaderItem":
                        level = current_level + 1

            desired_structure[item.self_ref] = {
                "kind": desired_kind,
                "level": level,
                "parent_ref": parent_ref,
            }
        return desired_structure

    def _build_desired_structure_from_solver(
        self,
        *,
        solved_structure: dict[str, dict[str, object]],
        filtered_section_header_refs: set[str],
    ) -> dict[str, dict[str, object]]:
        desired_structure: dict[str, dict[str, object]] = {}
        current_heading_ref: str | None = None

        for item, _ in self.result.document.iterate_items(with_groups=True):
            solved = solved_structure.get(item.self_ref)
            if solved is not None:
                desired_structure[item.self_ref] = {
                    "kind": solved["kind"],
                    "level": solved["level"],
                    "parent_ref": solved["parent_ref"],
                }
                if solved["kind"] == "SectionHeaderItem":
                    current_heading_ref = item.self_ref
                continue

            desired_kind = type(item).__name__
            if isinstance(item, SectionHeaderItem) and item.self_ref in filtered_section_header_refs:
                desired_kind = "TextItem"
            desired_structure[item.self_ref] = {
                "kind": desired_kind,
                "level": None,
                "parent_ref": current_heading_ref,
            }
        return desired_structure

    def _apply_rewrite_plan(self, doc: DoclingDocument, desired_structure: dict[str, dict[str, object]]) -> None:
        layout_invalid_refs = {
            reference
            for reference, classification in self.classify_layout_blocks().items()
            if classification.category in {"toc_line", "table_or_form", "caption", "contact_or_brand"}
        }
        doc_rewriter_mod.apply_rewrite_plan(
            result=self.result,
            doc=doc,
            desired_structure=desired_structure,
            layout_invalid_refs=layout_invalid_refs,
        )

    def process(self) -> None:  # noqa: C901
        hbm = HierarchyBuilderMetadata(self.result, self.source, self.raise_on_error)
        blocks = self.extract_blocks()
        layout_classifications = self.classify_layout_blocks()
        initial_headings = self.get_headers()
        anchor_result = build_anchor_pipeline(
            blocks=blocks,
            layout_classifications=layout_classifications,
            metadata_builder=hbm,
        )
        constraint_result = build_constraint_pipeline(
            blocks=blocks,
            outline_anchors=anchor_result.outline_anchors,
            numbering_anchors=anchor_result.numbering_anchors,
            visual_anchors=anchor_result.visual_anchors,
            local_structure_groups=anchor_result.local_structure_groups,
            layout_classifications=layout_classifications,
        )
        outline_refs = {anchor.reference for anchor in anchor_result.outline_anchors}
        headings = self.get_headers(outline_refs=outline_refs) if outline_refs else initial_headings

        metadata_root = None
        metadata_index: dict[str, tuple[HierarchicalHeader, int, str | None]] = {}
        if hbm.toc:
            metadata_root = hbm.infer()
            metadata_index = build_hierarchy_index(metadata_root)

        outline_index = build_outline_index_from_entries(headings, anchor_result.outline_result.entries)
        outline_validation = hbm.validate_headings(headings)
        total_header_refs = {heading["reference"] for heading in headings if heading.get("reference")}
        header_correction = bool(metadata_index) and outline_validation.use_outline
        original_section_header_refs = {
            item.self_ref
            for item, _ in self.result.document.iterate_items()
            if isinstance(item, SectionHeaderItem)
        }
        filtered_section_header_refs = original_section_header_refs - total_header_refs

        doc = self.result.document
        if anchor_result.outline_anchors or anchor_result.numbering_anchors or anchor_result.visual_anchors:
            desired_structure = self._build_desired_structure_from_solver(
                solved_structure=constraint_result.solved_structure,
                filtered_section_header_refs=filtered_section_header_refs,
            )
        else:
            heuristic_root = create_toc(headings)
            heuristic_index = build_hierarchy_index(heuristic_root)
            by_ref = dict(heuristic_index)
            if outline_index and outline_result.order_valid:
                by_ref.update(outline_index)
                header_correction = True
            if outline_validation.use_outline:
                by_ref.update(metadata_index)
                header_correction = True

            desired_structure = self._build_desired_structure(
                by_ref=by_ref,
                filtered_section_header_refs=filtered_section_header_refs,
                header_correction=header_correction,
                current_root=metadata_root if metadata_root is not None and outline_validation.use_outline else heuristic_root,
            )
        self._apply_rewrite_plan(doc, desired_structure)
