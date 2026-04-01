from dataclasses import dataclass
import re


@dataclass(frozen=True)
class OutlineEntry:
    title: str
    page_no: int
    level_hint: int
    anchor_hint: str | None
    source: str
    confidence: float


@dataclass(frozen=True)
class OutlineExtractionResult:
    entries: list[OutlineEntry]
    order_valid: bool
    coverage_hint: float
    ambiguity_count: int
    source_mix: tuple[str, ...]


def _parse_toc_line(line: str) -> OutlineEntry | None:
    normalized = " ".join(line.split()).strip()
    match = re.match(r"^(?P<title>.+?)\.{3,}\s*(?P<page>\d+)\s*$", normalized)
    if not match:
        return None

    title = match.group("title").strip()
    page_no = int(match.group("page"))
    level_hint = 1
    if re.match(r"^\d+(?:\.\d+)+", title):
        level_hint = title.split()[0].count(".") + 1
    return OutlineEntry(
        title=title,
        page_no=page_no,
        level_hint=level_hint,
        anchor_hint=None,
        source="toc_page",
        confidence=0.7,
    )


def extract_outline(
    *,
    bookmarks: list[tuple] | None = None,
    toc_lines: list[str] | None = None,
) -> OutlineExtractionResult:
    entries: list[OutlineEntry] = []
    sources: list[str] = []

    for level, title, page_no, _ in bookmarks or []:
        entries.append(
            OutlineEntry(
                title=title,
                page_no=page_no,
                level_hint=level,
                anchor_hint=None,
                source="bookmark",
                confidence=0.95,
            )
        )
        sources.append("bookmark")

    for line in toc_lines or []:
        if entry := _parse_toc_line(line):
            entries.append(entry)
            sources.append("toc_page")

    entries = sorted(entries, key=lambda entry: (entry.page_no, entry.level_hint, entry.source))
    page_nos = [entry.page_no for entry in entries]
    order_valid = page_nos == sorted(page_nos)
    coverage_hint = 0.0 if not entries else min(1.0, len(entries) / 4.0)
    ambiguity_count = 0
    source_mix = tuple(sorted(set(sources)))
    return OutlineExtractionResult(
        entries=entries,
        order_valid=order_valid,
        coverage_hint=coverage_hint,
        ambiguity_count=ambiguity_count,
        source_mix=source_mix,
    )
