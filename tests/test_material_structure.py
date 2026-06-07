from backend.app.core.context_excerpt import (
    dialogue_material_excerpt,
    pick_section_for_turn,
)
from backend.app.services import material_structure


def test_build_sections_from_numbered_headings():
    pages = [
        {
            "page": 1,
            "text": "1 Introduction to SINR\nSINR measures useful signal power.",
        },
        {
            "page": 2,
            "text": "2 Modulation Basics\nQAM maps bits to constellation points.",
        },
        {
            "page": 3,
            "text": "More detail on QAM constellations and noise.",
        },
    ]
    sections = material_structure.build_sections(pages)
    assert len(sections) >= 2
    assert sections[0]["title"] == "Introduction to SINR"
    assert sections[0]["page_start"] == 1
    assert sections[1]["title"] == "Modulation Basics"
    assert sections[1]["page_end"] >= 2


def test_build_outline_text():
    sections = [
        {"title": "Intro", "page_start": 1, "page_end": 2},
        {"title": "Modulation", "page_start": 3, "page_end": 5},
    ]
    outline = material_structure.build_outline_text(sections)
    assert "p.1–2 · Intro" in outline
    assert "p.3–5 · Modulation" in outline


def test_build_structure_fallback_document_section():
    pages = [{"page": 1, "text": "Plain paragraph without headings."}]
    structure = material_structure.build_structure(pages, page_count=1)
    assert structure["structure_version"] == 1
    assert len(structure["sections"]) == 1
    assert structure["sections"][0]["title"] == "Document"
    assert "p.1 · Document" in structure["outline_text"]


def test_assemble_excerpt_includes_page_markers():
    pages = [
        {"page": 1, "text": "Alpha"},
        {"page": 2, "text": "Beta"},
    ]
    excerpt = material_structure.assemble_excerpt_from_pages(pages)
    assert "--- Page 1 ---" in excerpt
    assert "--- Page 2 ---" in excerpt


def test_pick_section_rotates_with_user_turns():
    material = {
        "structure_version": 1,
        "sections": [
            {"id": "s1", "title": "Intro", "page_start": 1, "page_end": 1, "preview": "a"},
            {"id": "s2", "title": "Modulation", "page_start": 2, "page_end": 2, "preview": "b"},
        ],
        "pages": [
            {"page": 1, "text": "Intro text"},
            {"page": 2, "text": "Modulation text"},
        ],
    }
    sec0, _ = pick_section_for_turn(material, [])
    sec1, _ = pick_section_for_turn(material, [{"role": "user", "text": "hello"}])
    assert sec0["title"] == "Intro"
    assert sec1["title"] == "Modulation"


def test_pick_section_keyword_match():
    material = {
        "structure_version": 1,
        "sections": [
            {"id": "s1", "title": "Intro", "page_start": 1, "page_end": 1, "preview": "a"},
            {"id": "s2", "title": "Modulation Basics", "page_start": 2, "page_end": 2, "preview": "b"},
        ],
        "pages": [
            {"page": 1, "text": "Intro text"},
            {"page": 2, "text": "Modulation text"},
        ],
    }
    section, _ = pick_section_for_turn(
        material,
        [{"role": "user", "text": "I want to discuss modulation basics today."}],
    )
    assert section["title"] == "Modulation Basics"


def test_dialogue_material_excerpt_includes_outline_and_pages():
    material = {
        "structure_version": 1,
        "outline_text": "p.1 · Intro\np.2 · Modulation Basics",
        "sections": [
            {
                "id": "s1",
                "title": "Intro",
                "page_start": 1,
                "page_end": 1,
                "preview": "SINR measures signal quality.",
            }
        ],
        "pages": [{"page": 1, "text": "1 Intro\nSINR measures signal quality."}],
        "excerpt_summary": "fallback",
    }
    excerpt, has_location = dialogue_material_excerpt(material, [])
    assert has_location is True
    assert "Material outline:" in excerpt
    assert "p.1 · Intro" in excerpt
    assert 'section "Intro"' in excerpt
    assert "--- Page 1 ---" in excerpt
