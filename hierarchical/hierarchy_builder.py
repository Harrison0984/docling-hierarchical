from enum import Enum
import re
from typing import Any, Optional, Union

import numpy as np
from sklearn.cluster import DBSCAN
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from .enums import NumberingLevel, StyleAttributes
from .parsers import infer_header_level_letter, infer_header_level_numerical, infer_header_level_roman
from .types.hierarchical_header import HierarchicalHeader


class InconsistentNumberingException(Exception):
    def __init__(self) -> None:
        super().__init__(
            "Inconsistent numbering - either reading order is messed up or header numbering is not intended. Extract hierarchy from style only."
        )


class ImplausibleHeadingStructureException(Exception):
    def __init__(self) -> None:
        super().__init__("Hierarchy demands equal level heading, but no common parent was found!")


class DocumentHierarchyBuilder:
    def __init__(self, headings: list[dict]):
        self.headings: list[dict] = headings
        self._features: Optional[list[dict[Enum, Any]]] = None
        self._style_features: Optional[list[dict[StyleAttributes, float]]] = None

    @property
    def features(self) -> list[dict[Enum, Any]]:
        """
        Extract features from heading properties for number-based hierarchy inference.
        """
        if self._features is None:
            features = []
            for heading in self.headings:
                feature_dict = {
                    StyleAttributes.font_size: heading["font_size"],
                    StyleAttributes.bold: 1.0 if heading["is_bold"] else 0.0,
                    StyleAttributes.italic: 1.0 if heading["is_italic"] else 0.0,
                    NumberingLevel.level_latin: infer_header_level_roman(heading["text"]),
                    NumberingLevel.level_alpha: infer_header_level_letter(heading["text"]),
                    NumberingLevel.level_numerical: infer_header_level_numerical(heading["text"]),
                }
                features.append(feature_dict)
            self._features = features

        return self._features

    @property
    def style_features(self) -> list[dict[StyleAttributes, float]]:
        """
        Extract features from heading properties for clustering.
        """
        if self._style_features is None:
            features = []
            for heading in self.headings:
                feature_dict = {
                    StyleAttributes.font_size: heading["font_size"],
                    StyleAttributes.bold: 1.0 if heading["is_bold"] else 0.0,
                    StyleAttributes.italic: 1.0 if heading["is_italic"] else 0.0,
                }
                features.append(feature_dict)
            self._style_features = features

        return self._style_features

    @staticmethod
    def _gt_hierarchical(left: list[int], right: list[int]) -> bool:
        for i, j in zip(left, right):
            if i < j:
                return True
            if i > j:
                return False
        return len(right) > len(left)

    @staticmethod
    def _has_preferable_roman_sequence(features: list[dict[Enum, Any]]) -> bool:
        roman_values = sorted({
            vals[0]
            for vals in (feature[NumberingLevel.level_latin] for feature in features)
            if vals and len(vals) == 1 and vals[0] <= 20
        })
        consecutive_pairs = 0
        for previous, current in zip(roman_values, roman_values[1:]):
            if current == previous + 1:
                consecutive_pairs += 1
                if consecutive_pairs >= 2:
                    return True
            else:
                consecutive_pairs = 0
        return False

    @staticmethod
    def _level_matches(candidate_level: list[int] | None, expected_level: list[int]) -> bool:
        return candidate_level is not None and len(candidate_level) > 0 and candidate_level == expected_level

    def _find_existing_parent_for_level(
        self, root: HierarchicalHeader, new_parent: HierarchicalHeader, parent_level: list[int], kval: str
    ) -> HierarchicalHeader | None:
        ancestor = new_parent
        while ancestor is not None:
            if self._level_matches(getattr(ancestor, kval, None), parent_level):
                return ancestor
            ancestor = ancestor.parent

        for child in root.children:
            if self._level_matches(getattr(child, kval, None), parent_level):
                return child
        return None

    def _can_materialize_virtual_parent(self, root: HierarchicalHeader, new_parent: HierarchicalHeader) -> bool:
        return new_parent is root or new_parent.parent is root or new_parent.parent is None

    def _create_virtual_parent(self, root: HierarchicalHeader, parent_level: list[int], kval: str) -> HierarchicalHeader:
        virtual_parent = HierarchicalHeader(
            index=-1,
            text=None,
            parent=root,
            doc_ref=None,
            **{kval: parent_level},
        )

        insert_pos = len(root.children)
        for idx, child in enumerate(root.children):
            child_level = getattr(child, kval, None)
            if child_level is not None and len(child_level) > 0 and child_level > parent_level:
                insert_pos = idx
                break
        root.children.insert(insert_pos, virtual_parent)
        return virtual_parent

    def _find_or_create_virtual_parent(
        self, root: HierarchicalHeader, new_parent: HierarchicalHeader, new_level: list[int], kval: str
    ) -> tuple[HierarchicalHeader, bool]:
        if len(new_level) <= 1:
            return new_parent, False

        parent_level = new_level[:-1]
        if existing_parent := self._find_existing_parent_for_level(root, new_parent, parent_level, kval):
            return existing_parent, False
        if not self._can_materialize_virtual_parent(root, new_parent):
            return new_parent, False
        return self._create_virtual_parent(root, parent_level, kval), True

    def _infer_from_numbering(  # noqa: C901
        self, start_numbering_at_root: bool = True, ignore_numbering_of_title: bool = False
    ) -> Union[HierarchicalHeader, None]:
        numbering_types = NumberingLevel.__members__.values()

        # If the title starts with an "I " or an "A " or something like that then this can upset the whole logic - catch that...
        features = self.features
        if ignore_numbering_of_title:
            # this logic is too simple - it would be necessary to actually try and judge whether there is a heading
            font_size_clusters = self._cluster_headings_dbscan()
            # assume biggest font size is title:
            title_indices = [i for i, v in font_size_clusters.items() if v == 1]
            if len(title_indices) == 1:
                for k in numbering_types:
                    features[title_indices[0]][k] = []

        # some sort of heuristic on whether numbered headings exist:
        # import pdb
        # pdb.set_trace()
        prop_numbered = len([f for f in features if any(len(f[k]) > 0 for k in numbering_types)]) / len(self.headings)
        if prop_numbered <= 0.3:
            return None
        prefer_roman_sequence = self._has_preferable_roman_sequence(features)
        # Handle multiple numbering types: prefer numerical > alpha > roman > latin
        for f in features:
            numbered_types = [k for k in numbering_types if f[k]]
            if len(numbered_types) > 1:
                # Special case: letter sequence vs roman numeral
                # "a. " or "b. " or "c. " is almost always alpha (a=1, b=2, c=3)
                # Single letters C=100, D=500, etc. appearing alone are almost always false roman matches
                if NumberingLevel.level_alpha in numbered_types and NumberingLevel.level_latin in numbered_types:
                    alpha_vals = f[NumberingLevel.level_alpha]
                    roman_vals = f[NumberingLevel.level_latin]
                    if alpha_vals and roman_vals:
                        alpha_val = alpha_vals[0]
                        roman_val = roman_vals[0]

                        if prefer_roman_sequence and roman_val <= 20:
                            f[NumberingLevel.level_alpha] = []
                        elif alpha_val <= 10:
                            # a-i = 1-9: more likely letter sequence than roman I-IX
                            f[NumberingLevel.level_latin] = []
                        elif roman_val == 10:
                            # X. = roman 10, not alpha 24 (X is the only letter that could be roman)
                            f[NumberingLevel.level_alpha] = []
                        elif roman_val >= 50:
                            # C=100, D=500, M=1000, etc. - definitely false roman
                            f[NumberingLevel.level_latin] = []
                # Re-check numbered_types after clearing
                numbered_types = [k for k in numbering_types if f[k]]
                # Priority: numerical > alpha > roman > latin
                priority_order = [
                    NumberingLevel.level_numerical,
                    NumberingLevel.level_alpha,
                    NumberingLevel.level_latin,  # roman numerals are stored in level_latin
                ]
                for preferred in priority_order:
                    if preferred in numbered_types:
                        # Clear other numbering types
                        for k in numbered_types:
                            if k != preferred:
                                f[k] = []
                        break
        root = HierarchicalHeader()
        current = root
        first_number = True

        for i, f in enumerate(features):
            new_parent = None
            kwargs = {}
            for k in numbering_types:
                kval = k.value
                if new_level := f[k]:
                    kwargs = {k.value: new_level}
                    if first_number and start_numbering_at_root:
                        new_parent = root
                    elif current_level := getattr(current, kval):
                        if self._gt_hierarchical(current_level, new_level):
                            if len(new_level) > len(current_level):
                                if current_level == new_level[: len(current_level)]:
                                    new_parent = current
                                    break
                                else:
                                    # current and new are in different branches
                                    # (e.g., [2] vs [3, 1] - different first elements)
                                    # They should be siblings under their common ancestor
                                    # Don't traverse up further than necessary - stop at root's child level
                                    new_parent = current.parent if current.parent is not None else root
                                    break
                            else:
                                new_parent = current
                                while new_parent.parent is not None and (
                                    len(getattr(new_parent, kval)) >= len(new_level)
                                    or (
                                        hasattr(new_parent, kval)
                                        and (getattr(new_parent, kval) != new_level[: len(getattr(new_parent, kval))])
                                    )
                                ):
                                    new_parent = new_parent.parent
                                break
                        else:
                            # new_level is not a sub-level of current_level
                            # Check if they share a common prefix (should be siblings)
                            if current_level and new_level == current_level[: len(new_level)]:
                                # They share a prefix - find the common ancestor for sibling relationship
                                ancestor = current
                                while ancestor.parent is not None:
                                    parent_level = getattr(ancestor.parent, kval, None)
                                    if parent_level is not None and new_level == parent_level[: len(new_level)]:
                                        new_parent = ancestor.parent
                                        break
                                    ancestor = ancestor.parent
                                if new_parent is None:
                                    new_parent = ancestor.parent if ancestor.parent is not None else root
                            else:
                                # Different numbering branch - treat as new top-level
                                new_parent = root
                    else:
                        # switch of numbering style!
                        base_obj = current
                        # alternative: collect all possible parents and their numberings then select the one that has the minimum distance.
                        while True:
                            # serach upwards in a tree if this numbering type is continued at that point.
                            last_level, last_level_obj = base_obj.last_level_of_kind(k)
                            if last_level_obj is None:
                                # didn't find anything
                                break
                            if last_level and self._gt_hierarchical(last_level, new_level):
                                # a higher order hierarchy is continued
                                if len(new_level) > len(last_level):
                                    # new_parent = last_level_obj
                                    # break
                                    if last_level == new_level[: len(last_level)]:
                                        new_parent = last_level_obj
                                        break
                                    else:
                                        new_parent = last_level_obj
                                        while (
                                            new_parent.parent is not None
                                            and hasattr(new_parent, kval)
                                            and (
                                                getattr(new_parent, kval) != new_level[: len(getattr(new_parent, kval))]
                                            )
                                        ):
                                            new_parent = new_parent.parent
                                        break
                                elif len(new_level) < len(last_level):
                                    pass
                                else:
                                    # same length but different section - they should be siblings
                                    new_parent = last_level_obj.parent
                                    break
                            base_obj = last_level_obj
                        if new_parent is None:
                            # a new level is appended
                            new_parent = current
                            break
                    first_number = False
            if not new_parent:
                new_parent = current if current.any_level() or current.parent is None else current.parent

            # Check if we need to create a virtual parent for this level
            # Only for multi-level numbering like [3, 1] where [3] doesn't exist
            if kwargs:
                kval = list(kwargs.keys())[0]
                new_level = kwargs[kval]
                if len(new_level) > 1:
                    new_parent, created = self._find_or_create_virtual_parent(root, new_parent, new_level, kval)
                    if created:
                        current = new_parent

            new_obj = HierarchicalHeader(
                index=i,
                text=self.headings[i]["text"],
                parent=new_parent,
                doc_ref=self.headings[i].get("reference"),
                **kwargs,
            )
            new_parent.children.append(new_obj)
            current = new_obj
        return root

    def _infer_by_clustering(self) -> HierarchicalHeader:  # noqa: C901
        heading_to_level = self._cluster_headings_dbscan()
        root = HierarchicalHeader()
        current = root

        def gt_stylistic(level_fontsize: int, style_attrs: list[StyleAttributes], ref: HierarchicalHeader) -> bool:
            if ref.level_fontsize is None:
                return True
            if level_fontsize > ref.level_fontsize:
                return True
            if level_fontsize < ref.level_fontsize:
                return False
            return len(style_attrs) > len(ref.style_attrs)

        def eq_stylistic(level_fontsize: int, style_attrs: list[StyleAttributes], ref: HierarchicalHeader) -> bool:
            if ref.level_fontsize is None:
                return False
            return level_fontsize == ref.level_fontsize and len(style_attrs) == len(ref.style_attrs)

        for i, this_style in enumerate(self.style_features):
            new_parent = None
            this_fs_level = heading_to_level[i]
            this_style_attr = [k for k in [StyleAttributes.bold, StyleAttributes.italic] if this_style[k]]
            if gt_stylistic(this_fs_level, this_style_attr, current):
                # print(f"gt: {this_fs_level, this_style_attr} VS: {current.level_fontsize, current.style_attrs}")
                new_parent = current
            elif eq_stylistic(this_fs_level, this_style_attr, current):
                # print(f"eq: {this_fs_level, this_style_attr} VS: {current.level_fontsize, current.style_attrs}")
                if current.parent is not None:
                    new_parent = current.parent
                else:
                    raise ImplausibleHeadingStructureException()
            else:
                # go back up in hierarchy and try to find a new parent
                new_parent = current
                while new_parent.parent is not None and (
                    not gt_stylistic(this_fs_level, this_style_attr, new_parent)
                    or eq_stylistic(this_fs_level, this_style_attr, new_parent)
                ):
                    new_parent = new_parent.parent
                # print(f"fit parent for : {this_fs_level, this_style_attr} parent: {new_parent.level_fontsize, new_parent.style_attrs}")
            new_obj = HierarchicalHeader(
                index=i,
                text=self.headings[i]["text"],
                parent=new_parent,
                level_fontsize=this_fs_level,
                style_attrs=this_style_attr,
                doc_ref=self.headings[i].get("reference"),
            )
            new_parent.children.append(new_obj)
            current = new_obj

        return root

    def _cluster_headings_dbscan(self) -> dict[int, int]:
        style_features = self.style_features

        if len(self.headings) < 2:
            return dict.fromkeys(range(len(self.headings)), 1)

        style_features_numpy = np.array([[el[StyleAttributes.font_size]] for el in style_features])

        scaler = StandardScaler()
        features_scaled = scaler.fit_transform(style_features_numpy)

        min_samples_grid = list(range(1, min(len(self.headings), 4)))
        eps_grid = np.arange(0.05, 0.21, 0.01)

        best_score = None
        best_params = (eps_grid[0], min_samples_grid[0])
        for eps in eps_grid:
            for min_samples in min_samples_grid:
                dbscan = DBSCAN(eps=eps, min_samples=min_samples)
                labels = dbscan.fit_predict(features_scaled)
                if len(set(labels)) > 1 and len(set(labels)) != len(
                    labels
                ):  # At least two clusters required for silhouette
                    score = silhouette_score(features_scaled, labels)
                    if best_score is None or score > best_score:
                        best_score = score
                        best_params = (eps, min_samples)
        # print("best parameters", best_params)
        dbscan = DBSCAN(eps=best_params[0], min_samples=best_params[1])
        cluster_labels = dbscan.fit_predict(features_scaled)

        # Map clusters to hierarchy levels based on average font size
        cluster_stats = {}
        for cluster_id in np.unique(cluster_labels):
            mask = cluster_labels == cluster_id
            cluster_headings = [self.headings[i] for i in range(len(self.headings)) if mask[i]]
            avg_font_size = np.mean([h["font_size"] for h in cluster_headings])
            # print("cluster mean: ", np.mean([h['font_size'] for h in cluster_headings]), "std:", np.std([h['font_size'] for h in cluster_headings]))
            cluster_stats[cluster_id] = avg_font_size

        # Sort clusters by font size (largest = level 1)
        sorted_clusters = sorted(cluster_stats.items(), key=lambda x: x[1], reverse=True)
        cluster_to_level = {cluster_id: level + 1 for level, (cluster_id, _) in enumerate(sorted_clusters)}

        # Create mapping from heading index to hierarchy level
        heading_to_level = {}
        for i, cluster_id in enumerate(cluster_labels):
            heading_to_level[i] = cluster_to_level[cluster_id]

        return heading_to_level

    def infer(self) -> HierarchicalHeader:
        if len(self.headings) == 0:
            return HierarchicalHeader()
        try:
            if (root_node := self._infer_from_numbering()) is not None:
                return root_node
        except InconsistentNumberingException as e:
            print(f"WARNING: Inferring heading hierarchy from numbering failed. {e}")
            print("falling back to cluster-based")
            pass
        root_node = self._infer_by_clustering()
        return root_node


def cleanup_non_headings(headings: list[dict]) -> list[dict]:
    """Remove incorrectly identified headings.
    Docling sometimes identifies bold list elements and
    headers or footers as headings. Attempt to remove those.
    If header elements don't have a reference then they will be
    kept and not be checked.

    Args:
        headings (list[dict]): List of header dict elements.

    Returns:
        list[dict]: Filtered list of header dict elements.
    """
    ignore_refs = set()
    headings_by_text: dict[str, list[dict]] = {}
    normalized_groups: dict[str, list[dict]] = {}

    bullet_prefixes = ("•", "◦", "○", "o ", "- ", "– ")  # noqa: RUF001
    for h in headings:
        if not (ref := h.get("reference")):
            continue
        text = h["text"].strip()
        if h["text"].strip().startswith(bullet_prefixes):
            ignore_refs.add(ref)
        else:
            headings_by_text.setdefault(h["text"], []).append(h)
            normalized = _normalize_repeated_text(text)
            normalized_groups.setdefault(normalized, []).append(h)

    tolerance = 5.0
    for occurences in headings_by_text.values():
        if len(occurences) == 1:
            continue

        positions = [h.get("top_left", 0) for h in occurences]
        mean_font_size = sum([h.get("font_size", 0) for h in occurences]) / len(occurences)
        if np.std(positions) < max(tolerance, mean_font_size):  # all headings appear at same vertical position
            for h in occurences:
                ignore_refs.add(h["reference"])

    ignore_refs.update(_detect_repeated_header_footer_refs(normalized_groups))
    ignore_refs.update(_detect_obvious_noise_refs(headings))

    headings = [h for h in headings if (ref := h.get("reference")) is None or (ref not in ignore_refs)]
    return headings


def _normalize_repeated_text(text: str) -> str:
    normalized = re.sub(r"\s+", " ", text.strip()).lower()
    normalized = re.sub(r"\bpage\s+\d+\b", "page", normalized)
    normalized = re.sub(r"\b\d+\s*/\s*\d+\b", "page", normalized)
    normalized = re.sub(r"\b\d+\b", "#", normalized)
    return normalized


def _detect_repeated_header_footer_refs(normalized_groups: dict[str, list[dict]]) -> set[str]:
    ignored: set[str] = set()
    for group in normalized_groups.values():
        if len(group) < 2:
            continue
        page_numbers = {item.get("page_number") for item in group if item.get("page_number") is not None}
        if len(page_numbers) < 2:
            continue

        positions = [item.get("top_left", 0.0) for item in group]
        mean_position = sum(positions) / len(positions)
        font_size = sum(item.get("font_size", 0.0) for item in group) / len(group)
        position_stdev = float(np.std(positions))
        stable_position = position_stdev <= max(5.0, font_size)
        near_header = mean_position <= 60.0
        near_footer = mean_position >= 700.0
        if stable_position and (near_header or near_footer):
            ignored.update(item["reference"] for item in group if item.get("reference"))
    return ignored


def _detect_obvious_noise_refs(headings: list[dict]) -> set[str]:
    ignored: set[str] = set()
    for item in headings:
        ref = item.get("reference")
        if not ref:
            continue
        text = re.sub(r"\s+", " ", item["text"].strip())
        if not text:
            ignored.add(ref)
            continue
        if re.fullmatch(r"[Pp]", text):
            ignored.add(ref)
            continue
        if re.fullmatch(r"[!.\-–—_]+", text):
            ignored.add(ref)
            continue
        if re.fullmatch(r"(page\s*)?\d+", text, flags=re.IGNORECASE):
            ignored.add(ref)
            continue
    return ignored


def create_toc(headings: list[dict]) -> HierarchicalHeader:
    headings = cleanup_non_headings(headings)
    builder = DocumentHierarchyBuilder(headings)
    return builder.infer()
