from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional


@dataclass(frozen=True)
class HeadingGroupMember:
    reference: str
    text: str
    base_score: float
    style_score: float = 0.0
    body_score: float = 0.0


@dataclass(frozen=True)
class HeadingGroupDecision:
    reference: str
    group_key: tuple[str, tuple[int, ...] | None] | None
    resolve_as_heading: bool
    confidence: float


def _normalize_text(text: str) -> str:
    return " ".join(text.split()).strip()


def extract_numbering_prefix(text: str) -> tuple[int, ...] | None:
    normalized = _normalize_text(text)
    if not normalized:
        return None

    match = re.match(r"^(\d+(?:\.\d+)*)(?:[.)]?\s+|(?=[A-Za-z]))", normalized)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def extract_step_prefix(text: str) -> int | None:
    normalized = _normalize_text(text)
    if not normalized:
        return None

    match = re.match(r"^step\s+(\d+)(?:[.)-]?\s*|(?=[A-Za-z]))", normalized, flags=re.IGNORECASE)
    if not match:
        return None
    return int(match.group(1))


def extract_group_key(text: str) -> tuple[str, tuple[int, ...] | None] | None:
    numbering_prefix = extract_numbering_prefix(text)
    if numbering_prefix:
        if len(numbering_prefix) >= 2 and numbering_prefix[-1] == 0:
            return ("numbering_zero", numbering_prefix[:-1])
        return ("numbering", numbering_prefix[:-1])

    if extract_step_prefix(text) is not None:
        return ("step", None)

    return None


def _member_vote(member: HeadingGroupMember) -> bool:
    return (member.base_score + member.style_score - member.body_score) > 0.0


def _has_strong_style_override(member: HeadingGroupMember) -> bool:
    return (member.style_score - member.body_score) >= 1.0


def _resolve_group(members: list[HeadingGroupMember]) -> dict[str, HeadingGroupDecision]:
    heading_votes = sum(1 for member in members if _member_vote(member))
    non_heading_votes = len(members) - heading_votes
    majority_heading = heading_votes > non_heading_votes

    decisions: dict[str, HeadingGroupDecision] = {}
    for member in members:
        resolve_as_heading = majority_heading
        if _has_strong_style_override(member):
            resolve_as_heading = _member_vote(member)

        confidence = 1.0 if heading_votes == 0 or non_heading_votes == 0 else 0.75
        decisions[member.reference] = HeadingGroupDecision(
            reference=member.reference,
            group_key=extract_group_key(member.text),
            resolve_as_heading=resolve_as_heading,
            confidence=confidence,
        )
    return decisions


def resolve_heading_groups(members: list[HeadingGroupMember]) -> dict[str, HeadingGroupDecision]:
    grouped: dict[tuple[str, tuple[int, ...] | None], list[HeadingGroupMember]] = {}
    decisions: dict[str, HeadingGroupDecision] = {}

    for member in members:
        group_key = extract_group_key(member.text)
        if group_key is None:
            decisions[member.reference] = HeadingGroupDecision(
                reference=member.reference,
                group_key=None,
                resolve_as_heading=_member_vote(member),
                confidence=1.0,
            )
            continue
        grouped.setdefault(group_key, []).append(member)

    for group_key, group_members in grouped.items():
        if len(group_members) < 2:
            member = group_members[0]
            decisions[member.reference] = HeadingGroupDecision(
                reference=member.reference,
                group_key=group_key,
                resolve_as_heading=_member_vote(member),
                confidence=1.0,
            )
            continue
        decisions.update(_resolve_group(group_members))

    return decisions
