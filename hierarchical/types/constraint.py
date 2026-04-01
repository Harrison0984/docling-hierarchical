from dataclasses import dataclass
from enum import StrEnum


class ConstraintKind(StrEnum):
    MUST_BE_HEADING = "must_be_heading"
    MUST_BE_LIST_ITEM = "must_be_list_item"
    MUST_NOT_BE_HEADING = "must_not_be_heading"
    MUST_BE_SAME_LEVEL = "must_be_same_level"
    MUST_BE_PARENT_OF = "must_be_parent_of"
    PREFER_LEVEL = "prefer_level"
    PREFER_PARENT = "prefer_parent"


@dataclass(frozen=True)
class Constraint:
    kind: ConstraintKind
    reference: str
    target_reference: str | None = None
    level: int | None = None
    confidence: float = 1.0
