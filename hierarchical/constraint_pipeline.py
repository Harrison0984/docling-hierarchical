from dataclasses import dataclass

from hierarchical.constraints import build_constraints
from hierarchical.structure_solver import solve_structure
from hierarchical.types.document_block import DocumentBlock


@dataclass(frozen=True)
class ConstraintPipelineResult:
    constraints: list[object]
    solved_structure: dict[str, dict[str, object]]


def build_constraint_pipeline(
    *,
    blocks: list[DocumentBlock],
    outline_anchors: list[object],
    numbering_anchors: list[object],
    visual_anchors: list[object],
    local_structure_groups: list[object],
    layout_classifications: dict[str, object],
) -> ConstraintPipelineResult:
    constraints = build_constraints(
        blocks=blocks,
        outline_anchors=outline_anchors,
        numbering_anchors=numbering_anchors,
        visual_anchors=visual_anchors,
        local_structure_groups=local_structure_groups,
        layout_classifications=layout_classifications,
    )
    solved_structure = solve_structure(blocks=blocks, constraints=constraints)
    return ConstraintPipelineResult(constraints=constraints, solved_structure=solved_structure)
