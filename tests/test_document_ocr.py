import asyncio

from backend.app.services import document_ocr


def test_mock_ocr_ordering_menu():
    text, used_mock = asyncio.run(
        document_ocr.ocr_image_bytes(b"fake-png", "image/png", scenario_id="ordering")
    )
    assert used_mock is True
    assert "Salmon" in text or "Soup" in text


def test_mock_ocr_meeting_slides():
    text, used_mock = asyncio.run(
        document_ocr.ocr_image_bytes(b"fake-png", "image/png", scenario_id="meeting")
    )
    assert used_mock is True
    assert "Modulation" in text or "OFDM" in text
