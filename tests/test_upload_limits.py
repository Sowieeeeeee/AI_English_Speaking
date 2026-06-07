from backend.app.core import upload_limits


def test_file_size_limit_is_10mb():
    assert upload_limits.MAX_FILE_MB == 10
    assert upload_limits.MAX_FILE_BYTES == 10 * 1024 * 1024


def test_context_and_ocr_limits_increased():
    assert upload_limits.MAX_CONTEXT_CHARS == 8000
    assert upload_limits.DIALOGUE_EXCERPT_CHARS == 2000
    assert upload_limits.MAX_PAGE_TEXT_CHARS == 3000
    assert upload_limits.MAX_OCR_PAGES == 10
    assert upload_limits.SCENE_OPENING_EXCERPT_CHARS == 4000
    assert upload_limits.CONTEXT_SCENE_EXCERPT_CHARS == 5000
