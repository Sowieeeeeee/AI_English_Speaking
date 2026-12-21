import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from backend.app.core.upload_limits import DIALOGUE_EXCERPT_CHARS, MAX_CONTEXT_CHARS, MAX_FILE_BYTES
from backend.app.services import context_extractor

FIXTURES = Path(__file__).parent / "fixtures"


class _FakeUpload:
    def __init__(self, filename: str, data: bytes) -> None:
        self.filename = filename
        self._data = data

    async def read(self) -> bytes:
        return self._data


def test_extract_resume_txt():
    data = (FIXTURES / "sample_resume.txt").read_bytes()
    upload = _FakeUpload("resume.txt", data)
    result = asyncio.run(context_extractor.extract_context_material("interview", upload))
    assert result["context_type"] == "resume"
    assert result["filename"] == "resume.txt"
    assert "Python" in result["excerpt"]
    assert result["preview"]
    assert result["extraction_method"] == "text"
    assert result["mock_ocr"] is False
    assert result["char_count"] <= MAX_CONTEXT_CHARS
    assert "excerpt_summary" in result
    assert len(result["excerpt_summary"]) <= DIALOGUE_EXCERPT_CHARS
    assert result.get("structure_version") == 1
    assert result.get("page_count") == 1
    assert result.get("pages")
    assert result.get("outline_text")


def test_extract_menu_image_uses_ocr_mock():
    upload = _FakeUpload("menu.png", b"\x89PNG fake image bytes")
    result = asyncio.run(context_extractor.extract_context_material("ordering", upload))
    assert result["extraction_method"] == "ocr"
    assert result["mock_ocr"] is True
    assert "Salmon" in result["excerpt"] or "Soup" in result["excerpt"]


def test_extract_pdf_without_text_layer_falls_back_to_ocr():
    minimal_pdf = (
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/MediaBox[0 0 200 200]/Parent 2 0 R>>endobj\n"
        b"xref\n0 4\n0000000000 65535 f \n"
        b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n0\n%%EOF"
    )
    upload = _FakeUpload("scan.pdf", minimal_pdf)

    with patch(
        "backend.app.services.context_extractor._ocr_pdf_pages",
        new=AsyncMock(
            return_value=(
                [{"page": 1, "text": "Grilled Salmon $18\nCaesar Salad $8", "char_count": 33}],
                1,
                True,
            )
        ),
    ):
        result = asyncio.run(context_extractor.extract_context_material("ordering", upload))

    assert result["extraction_method"] == "ocr"
    assert "Salmon" in result["excerpt"]
    assert result["pages"][0]["page"] == 1


def test_extract_rejects_unknown_scenario():
    upload = _FakeUpload("x.txt", b"hello")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(context_extractor.extract_context_material("unknown", upload))
    assert exc.value.status_code == 400


def test_extract_rejects_bad_extension():
    upload = _FakeUpload("menu.docx", b"data")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(context_extractor.extract_context_material("ordering", upload))
    assert exc.value.status_code == 400


def test_build_messages_includes_context():
    from backend.app.services import llm

    material = {
        "context_type": "resume",
        "excerpt": "Python developer at Acme Corp",
        "filename": "cv.txt",
        "prompt_label": "Use the resume.",
    }
    messages = llm._build_messages("interview", [], context_material=material)
    content = messages[0]["content"]
    assert "Python developer at Acme Corp" in content
    assert "cv.txt" in content


def test_build_messages_includes_structured_outline():
    from backend.app.services import llm

    material = {
        "context_type": "reference",
        "filename": "lecture.pdf",
        "prompt_label": "Use the reference.",
        "structure_version": 1,
        "outline_text": "p.1 · Introduction to SINR\np.2–3 · Modulation Basics",
        "sections": [
            {
                "id": "s1",
                "title": "Introduction to SINR",
                "page_start": 1,
                "page_end": 1,
                "preview": "SINR measures useful signal.",
            }
        ],
        "pages": [{"page": 1, "text": "1 Introduction to SINR\nBody text."}],
    }
    messages = llm._build_messages("custom", [], context_material=material)
    content = messages[0]["content"]
    assert "Material outline:" in content
    assert "Introduction to SINR" in content
    assert "On page N, under [Section Title]" in content


def test_selected_text_builder_keeps_only_confirmed_excerpt():
    selected = "PAGE 1\nPython developer at Acme Corp"
    result = context_extractor.build_context_material_from_text(
        "interview",
        selected,
        filename="resume.txt",
    )
    assert result["filename"] == "resume.txt"
    assert "Acme Corp" in result["excerpt"]
    assert "UNSELECTED_MARKER" not in result["excerpt"]
    assert result["extraction_method"] == "selected-text"


def test_context_preview_does_not_create_session(client):
    response = client.post(
        "/api/context/preview",
        data={"scenario_id": "interview"},
        files={"context_file": ("resume.txt", b"Python developer at Acme Corp", "text/plain")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "resume.txt"
    assert "Acme Corp" in body["excerpt"]
    assert client.get("/api/sessions").status_code == 200
