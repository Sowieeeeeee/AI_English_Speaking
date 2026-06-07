"""Build page/section structure from uploaded learning materials."""

from __future__ import annotations

import re
from typing import Any

from backend.app.core.context_excerpt import truncate_text
from backend.app.core.upload_limits import MAX_PAGE_TEXT_CHARS

STRUCTURE_VERSION = 1
SECTION_PREVIEW_CHARS = 180
PAGE_MARKER = "--- Page {page} ---"

_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\s+(.+)$")
_CHAPTER_HEADING = re.compile(r"^(?:Chapter|Section)\s+(\d+)[:\.]?\s*(.+)$", re.I)
_CHINESE_HEADING = re.compile(r"^第[一二三四五六七八九十百零\d]+[章节部分][：:\s]?(.*)$")
_MD_HEADING = re.compile(r"^(#{1,3})\s+(.+)$")
_ALL_CAPS_HEADING = re.compile(r"^[A-Z][A-Z0-9\s\-/&]{3,}$")


def has_structure(context_material: dict | None) -> bool:
    if not context_material:
        return False
    return bool(context_material.get("structure_version") and context_material.get("pages"))


def assemble_excerpt_from_pages(pages: list[dict]) -> str:
    parts: list[str] = []
    for item in pages:
        page_num = item.get("page")
        text = (item.get("text") or "").strip()
        if not text:
            continue
        parts.append(PAGE_MARKER.format(page=page_num))
        parts.append(text)
    return "\n\n".join(parts)


def _format_page_range(page_start: int, page_end: int) -> str:
    if page_start == page_end:
        return f"p.{page_start}"
    return f"p.{page_start}–{page_end}"


def _heading_level_from_number(number: str) -> int:
    return number.count(".") + 1


def _is_short_title_candidate(line: str, next_line: str | None) -> bool:
    if not line or len(line) > 80:
        return False
    if line.endswith((".", "?", "!")):
        return False
    if next_line and len(next_line) < 40:
        return False
    alpha = [c for c in line if c.isalpha()]
    if alpha and line == line.upper():
        return True
    if next_line and len(next_line) >= 40:
        return True
    return False


def _detect_heading(line: str, next_line: str | None = None) -> tuple[int, str] | None:
    stripped = line.strip()
    if not stripped:
        return None

    md = _MD_HEADING.match(stripped)
    if md:
        return len(md.group(1)), md.group(2).strip()

    chapter = _CHAPTER_HEADING.match(stripped)
    if chapter:
        return 1, chapter.group(2).strip() or f"Chapter {chapter.group(1)}"

    numbered = _NUMBERED_HEADING.match(stripped)
    if numbered:
        return _heading_level_from_number(numbered.group(1)), numbered.group(2).strip()

    chinese = _CHINESE_HEADING.match(stripped)
    if chinese:
        title = chinese.group(1).strip() or stripped
        return 1, title

    if _ALL_CAPS_HEADING.match(stripped):
        return 2, stripped.title()

    if _is_short_title_candidate(stripped, next_line):
        return 2, stripped

    return None


def _section_preview(page_text: str, title: str) -> str:
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    body_parts: list[str] = []
    for line in lines:
        if line == title:
            continue
        body_parts.append(line)
        if len(" ".join(body_parts)) >= SECTION_PREVIEW_CHARS:
            break
    preview = " ".join(body_parts).strip()
    if not preview:
        preview = page_text.strip()
    return truncate_text(preview, SECTION_PREVIEW_CHARS)


def _collect_heading_hits(pages: list[dict]) -> list[dict]:
    hits: list[dict] = []
    seen: set[tuple[int, str]] = set()
    for page_item in pages:
        page_num = int(page_item["page"])
        lines = [ln.strip() for ln in (page_item.get("text") or "").splitlines()]
        for idx, line in enumerate(lines):
            if not line:
                continue
            next_line = lines[idx + 1] if idx + 1 < len(lines) else None
            detected = _detect_heading(line, next_line)
            if not detected:
                continue
            level, title = detected
            key = (page_num, title.lower())
            if key in seen:
                continue
            seen.add(key)
            hits.append(
                {
                    "title": title,
                    "page_start": page_num,
                    "level": level,
                    "page_text": page_item.get("text") or "",
                }
            )
    return hits


def build_sections(pages: list[dict]) -> list[dict]:
    if not pages:
        return []

    hits = _collect_heading_hits(pages)
    if not hits:
        first_page = int(pages[0]["page"])
        last_page = int(pages[-1]["page"])
        preview = _section_preview(pages[0].get("text") or "", "Document")
        return [
            {
                "id": "s1",
                "title": "Document",
                "page_start": first_page,
                "page_end": last_page,
                "level": 1,
                "preview": preview,
            }
        ]

    page_numbers = [int(p["page"]) for p in pages]
    max_page = max(page_numbers)
    sections: list[dict] = []
    for index, hit in enumerate(hits):
        next_start = hits[index + 1]["page_start"] if index + 1 < len(hits) else max_page + 1
        page_end = max(hit["page_start"], next_start - 1)
        sections.append(
            {
                "id": f"s{index + 1}",
                "title": hit["title"],
                "page_start": hit["page_start"],
                "page_end": page_end,
                "level": hit["level"],
                "preview": _section_preview(hit["page_text"], hit["title"]),
            }
        )
    return sections


def build_outline_text(sections: list[dict], *, ocr_partial: bool = False, ocr_pages: int = 0) -> str:
    lines = [
        f"{_format_page_range(sec['page_start'], sec['page_end'])} · {sec['title']}"
        for sec in sections
    ]
    if ocr_partial and ocr_pages:
        lines.append(f"(OCR covers first {ocr_pages} pages only)")
    return "\n".join(lines)


def normalize_pages(pages: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for item in pages:
        text = (item.get("text") or "").strip()
        if not text:
            continue
        if len(text) > MAX_PAGE_TEXT_CHARS:
            text = truncate_text(text, MAX_PAGE_TEXT_CHARS)
        page_num = int(item["page"])
        normalized.append({"page": page_num, "text": text, "char_count": len(text)})
    return normalized


def build_structure(
    pages: list[dict],
    *,
    page_count: int | None = None,
    ocr_partial: bool = False,
) -> dict[str, Any]:
    normalized = normalize_pages(pages)
    total_pages = page_count or (normalized[-1]["page"] if normalized else 0)
    sections = build_sections(normalized)
    ocr_pages = len(normalized) if ocr_partial else 0
    outline_text = build_outline_text(
        sections,
        ocr_partial=ocr_partial,
        ocr_pages=ocr_pages,
    )
    return {
        "structure_version": STRUCTURE_VERSION,
        "page_count": total_pages,
        "pages": normalized,
        "sections": sections,
        "outline_text": outline_text,
        "ocr_partial": ocr_partial,
    }
