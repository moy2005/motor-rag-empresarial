import pytest

from motor_rag.ingestion.domain.jobs import (
    ERROR_DETAILS,
    ErrorCode,
    IngestionError,
    InvalidTransitionError,
    Stage,
    check_transition,
)
from motor_rag.ingestion.domain.pages import (
    ExtractedPage,
    ExtractionMethod,
    TextBox,
    clean_text,
    needs_ocr,
    normalize_box,
)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (Stage.QUEUED, Stage.VALIDATING),
        (Stage.VALIDATING, Stage.EXTRACTING),
        (Stage.EXTRACTING, Stage.CHUNKING),
        (Stage.CHUNKING, Stage.EMBEDDING),
        (Stage.EMBEDDING, Stage.PUBLISHING),
        (Stage.PUBLISHING, Stage.INDEXED),
        (Stage.EXTRACTING, Stage.QUEUED),
        (Stage.FAILED, Stage.QUEUED),
        (Stage.VALIDATING, Stage.FAILED),
    ],
)
def test_allowed_transitions(current: Stage, target: Stage) -> None:
    assert check_transition(current, target) is target


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (Stage.QUEUED, Stage.PUBLISHING),
        (Stage.INDEXED, Stage.QUEUED),
        (Stage.INDEXED, Stage.FAILED),
        (Stage.FAILED, Stage.INDEXED),
        (Stage.EXTRACTING, Stage.VALIDATING),
        (Stage.EXTRACTING, Stage.PUBLISHING),
        (Stage.CHUNKING, Stage.PUBLISHING),
    ],
)
def test_forbidden_transitions(current: Stage, target: Stage) -> None:
    with pytest.raises(InvalidTransitionError):
        check_transition(current, target)


def test_every_error_explains_what_to_do() -> None:
    assert set(ERROR_DETAILS) == set(ErrorCode)
    for code in ErrorCode:
        error = IngestionError(code)
        assert error.error_code is code
        assert error.detail.endswith(".")


def test_box_is_normalized_from_the_top_left() -> None:
    box = normalize_box("Hola", 72, 700, 172, 712, 612, 792)
    assert (box.x0, box.x1) == (round(72 / 612, 5), round(172 / 612, 5))
    assert box.y0 == round(1 - 712 / 792, 5)
    assert box.y1 == round(1 - 700 / 792, 5)


def test_box_outside_the_page_is_clamped() -> None:
    box = normalize_box("x", -10, -10, 700, 900, 612, 792)
    assert (box.x0, box.y0, box.x1, box.y1) == (0.0, 0.0, 1.0, 1.0)


@pytest.mark.parametrize("coords", [(-0.1, 0, 1, 1), (0, 0, 1.2, 1), (0.5, 0, 0.4, 1)])
def test_invalid_boxes_are_rejected(coords: tuple[float, float, float, float]) -> None:
    with pytest.raises(ValueError, match=r"\("):
        TextBox("x", *coords)


def test_pages_with_little_text_ask_for_ocr() -> None:
    assert needs_ocr("  \n 12 \n")
    assert not needs_ocr("Política de viajes del personal, vigente desde enero.")
    scanned = ExtractedPage(number=1, text="", method=ExtractionMethod.PDF_TEXT)
    markdown = ExtractedPage(number=1, text="", method=ExtractionMethod.MARKDOWN)
    assert scanned.needs_ocr
    assert not markdown.needs_ocr


def test_text_is_cleaned_of_nulls_and_carriage_returns() -> None:
    assert clean_text("a\r\nb\rc\x00d") == "a\nb\ncd"
