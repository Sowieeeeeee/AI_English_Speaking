"""Slim material excerpts for dialogue vs full storage for preview."""

from __future__ import annotations

import re

from backend.app.core.upload_limits import DIALOGUE_EXCERPT_CHARS
from backend.app.services.spoken_text import normalize_for_llm_context

LOCATION_CITATION_HINT = (
    "When a material outline is provided, ground your questions in specific locations. "
    'Prefer: "On page N, under [Section Title], ..." then one short question. '
    "Do not invent page numbers or section titles not in the outline."
)


def has_structure(context_material: dict | None) -> bool:
    if not context_material:
        return False
    return bool(context_material.get("structure_version") and context_material.get("pages"))


def truncate_text(text: str, limit: int) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3].rstrip() + "..."


def _normalize_excerpt_text(text: str) -> str:
    return normalize_for_llm_context(text)


def dialogue_excerpt(context_material: dict | None) -> str:
    """Flat excerpt fallback when no structure is available."""
    if not context_material:
        return ""
    summary = (context_material.get("excerpt_summary") or "").strip()
    if summary:
        return _normalize_excerpt_text(summary)
    raw = truncate_text(context_material.get("excerpt") or "", DIALOGUE_EXCERPT_CHARS)
    return _normalize_excerpt_text(raw)


def _latest_user_text(history: list[dict]) -> str:
    for item in reversed(history):
        if item.get("role") == "user":
            return (item.get("text") or item.get("content") or "").strip()
    return ""


def _keyword_section_index(sections: list[dict], user_text: str) -> int | None:
    if not user_text:
        return None
    lowered = user_text.lower()
    for index, section in enumerate(sections):
        title = (section.get("title") or "").strip()
        if not title or title.lower() == "document":
            continue
        if title.lower() in lowered:
            return index
        for token in re.findall(r"[A-Za-z]{4,}", title):
            if token.lower() in lowered:
                return index
    return None


def pick_section_for_turn(
    context_material: dict,
    history: list[dict],
) -> tuple[dict | None, int]:
    sections = context_material.get("sections") or []
    if not sections:
        return None, 0

    keyword_index = _keyword_section_index(sections, _latest_user_text(history))
    if keyword_index is not None:
        return sections[keyword_index], keyword_index

    user_turns = sum(1 for item in history if item.get("role") == "user")
    index = user_turns % len(sections)
    return sections[index], index


def pages_text_for_section(context_material: dict, section: dict) -> str:
    pages = context_material.get("pages") or []
    page_start = int(section.get("page_start") or 1)
    page_end = int(section.get("page_end") or page_start)
    parts: list[str] = []
    for page_item in pages:
        page_num = int(page_item.get("page") or 0)
        if page_start <= page_num <= page_end:
            text = _normalize_excerpt_text((page_item.get("text") or "").strip())
            if text:
                parts.append(f"--- Page {page_num} ---\n{text}")
    combined = "\n\n".join(parts).strip()
    if combined:
        return truncate_text(combined, DIALOGUE_EXCERPT_CHARS)
    preview = _normalize_excerpt_text((section.get("preview") or "").strip())
    return truncate_text(preview, DIALOGUE_EXCERPT_CHARS)


def dialogue_material_excerpt(
    context_material: dict | None,
    history: list[dict] | None = None,
) -> tuple[str, bool]:
    """
    Returns (excerpt_for_llm, has_location_structure).
    Uses outline + targeted page/section text when structure exists.
    """
    if not context_material:
        return "", False
    if not has_structure(context_material):
        return dialogue_excerpt(context_material), False

    history = history or []
    outline = (context_material.get("outline_text") or "").strip()
    section, _ = pick_section_for_turn(context_material, history)
    parts: list[str] = []
    if outline:
        parts.append("Material outline:")
        parts.append(_normalize_excerpt_text(outline))
    if section:
        title = section.get("title") or "Document"
        page_start = section.get("page_start")
        page_end = section.get("page_end")
        parts.append(
            f'Relevant excerpt (pages {page_start}–{page_end}, section "{title}"):'
        )
        parts.append(pages_text_for_section(context_material, section))
    elif outline:
        parts.append("Relevant excerpt:")
        parts.append(dialogue_excerpt(context_material))
    else:
        return dialogue_excerpt(context_material), False

    return "\n".join(parts).strip(), True


def scene_excerpt(context_material: dict | None) -> str:
    """Excerpt for scene-opening LLM calls (custom_scene, etc.)."""
    if not context_material:
        return ""
    if has_structure(context_material):
        outline = (context_material.get("outline_text") or "").strip()
        sections = context_material.get("sections") or []
        preview = (
            _normalize_excerpt_text((sections[0].get("preview") or "").strip())
            if sections
            else ""
        )
        combined = "\n".join(
            part for part in (_normalize_excerpt_text(outline), preview) if part
        )
        return truncate_text(combined, DIALOGUE_EXCERPT_CHARS)
    return dialogue_excerpt(context_material)
