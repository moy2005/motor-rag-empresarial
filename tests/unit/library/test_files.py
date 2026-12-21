from datetime import date
from zoneinfo import ZoneInfo

import pytest

from motor_rag.library.domain.documents import (
    InvalidExpiryError,
    InvalidTagsError,
    InvalidTitleError,
    clean_tags,
    clean_title,
    expiry_end_of_day,
    safe_filename,
)
from motor_rag.library.domain.files import (
    MEGABYTE,
    EmptyFileError,
    FileKind,
    FileTooLargeError,
    SuspiciousArchiveError,
    UnsupportedFileError,
    UploadLimits,
    UploadQuotaError,
    UploadUse,
    check_docx_expansion,
    check_quota,
    check_size,
    expected_kind,
)

LIMITS = UploadLimits(max_bytes=5 * MEGABYTE)


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("informe.pdf", FileKind.PDF),
        ("INFORME.PDF", FileKind.PDF),
        ("contrato.docx", FileKind.DOCX),
        ("notas.md", FileKind.MARKDOWN),
        ("notas.markdown", FileKind.MARKDOWN),
    ],
)
def test_expected_kind_comes_from_the_extension(name: str, kind: FileKind) -> None:
    assert expected_kind(name) is kind


@pytest.mark.parametrize("name", ["foto.png", "viejo.doc", "script.exe", "sin-extension", ""])
def test_other_extensions_are_rejected(name: str) -> None:
    with pytest.raises(UnsupportedFileError):
        expected_kind(name)


def test_size_limits() -> None:
    check_size(1, LIMITS)
    check_size(5 * MEGABYTE, LIMITS)
    with pytest.raises(EmptyFileError):
        check_size(0, LIMITS)
    with pytest.raises(FileTooLargeError, match="5 MB"):
        check_size(5 * MEGABYTE + 1, LIMITS)


def test_docx_expansion_limits() -> None:
    check_docx_expansion(
        entries=20, compressed_bytes=MEGABYTE, expanded_bytes=10 * MEGABYTE, limits=LIMITS
    )
    with pytest.raises(SuspiciousArchiveError):
        check_docx_expansion(20, MEGABYTE, 101 * MEGABYTE, LIMITS)
    with pytest.raises(SuspiciousArchiveError):
        check_docx_expansion(6000, MEGABYTE, MEGABYTE, LIMITS)
    with pytest.raises(SuspiciousArchiveError):
        check_docx_expansion(5, 1000, 300 * MEGABYTE, LIMITS)


def test_title_defaults_to_the_filename() -> None:
    assert clean_title("  Manual   de  ventas ", "x.pdf") == "Manual de ventas"
    assert clean_title("", "Política de viajes 2026.pdf") == "Política de viajes 2026"
    with pytest.raises(InvalidTitleError):
        clean_title("x" * 201, "a.pdf")
    with pytest.raises(InvalidTitleError):
        clean_title(" ", "")


def test_safe_filename_drops_paths_and_odd_characters() -> None:
    assert safe_filename("C:\\Users\\ana\\informe.pdf") == "informe.pdf"
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename('a"b<c>\x00.pdf') == "abc.pdf"
    assert safe_filename("") == "documento"


def test_tags_are_cleaned_and_deduplicated() -> None:
    assert clean_tags(" Viajes ,políticas, viajes,, 2026 ") == ("Viajes", "políticas", "2026")
    assert clean_tags("") == ()
    with pytest.raises(InvalidTagsError):
        clean_tags("x" * 41)
    with pytest.raises(InvalidTagsError):
        clean_tags(",".join(str(n) for n in range(11)))


def test_expiry_lasts_the_whole_chosen_day() -> None:
    zone = ZoneInfo("America/Mexico_City")
    today = date(2026, 12, 15)
    end = expiry_end_of_day(date(2026, 12, 31), today, zone)
    assert end is not None
    assert (end.date(), end.hour, end.minute) == (date(2026, 12, 31), 23, 59)
    assert end.tzinfo == zone
    assert expiry_end_of_day(today, today, zone) is not None
    assert expiry_end_of_day(None, today, zone) is None
    with pytest.raises(InvalidExpiryError):
        expiry_end_of_day(date(2026, 12, 14), today, zone)


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("..\\..\\windows\\a.pdf", "a.pdf"),
        ("../../etc/passwd.md", "passwd.md"),
        ('a"b<c>d|e:f*g?.md', "abcdefg.md"),
        ("linea\r\nSet-Cookie: x.md", "lineaSet-Cookie x.md"),
        ("\x00\x1b[31m.md", "[31m.md"),
        ("", "documento"),
        ("/", "documento"),
        ("a" * 300, "a" * 255),
    ],
)
def test_safe_filename_strips_paths_and_controls(raw: str, clean: str) -> None:
    assert safe_filename(raw) == clean


class TestQuota:
    """Límite de subida por persona en 24 horas (fase 9)."""

    limits = UploadLimits(max_bytes=MEGABYTE, daily_bytes=10 * MEGABYTE, daily_files=3)

    def test_within_the_limits(self) -> None:
        check_quota(self.limits, UploadUse(files=2, size_bytes=9 * MEGABYTE), MEGABYTE)

    def test_one_file_too_many(self) -> None:
        with pytest.raises(UploadQuotaError, match="3 archivos"):
            check_quota(self.limits, UploadUse(files=3), 1)

    def test_too_many_megabytes(self) -> None:
        with pytest.raises(UploadQuotaError, match="te quedan 1 MB"):
            check_quota(self.limits, UploadUse(files=1, size_bytes=9 * MEGABYTE), 2 * MEGABYTE)

    def test_without_limits(self) -> None:
        check_quota(UploadLimits(max_bytes=1), UploadUse(files=10**6, size_bytes=10**12), 10)
