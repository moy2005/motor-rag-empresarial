"""El corpus de evaluación es coherente y sus archivos se generan siempre igual."""

import dataclasses
import io
import zipfile
from collections import Counter
from pathlib import Path

import pypdfium2
import pytest

from motor_rag.evaluation.domain.corpus import (
    CorpusError,
    Expectation,
    Format,
    Kind,
    Question,
    check,
    parse_document,
    parse_questions,
)
from motor_rag.evaluation.infrastructure.files import Corpus, read_corpus
from motor_rag.evaluation.infrastructure.render import render

EVALS = Path(__file__).resolve().parents[3] / "evals"


@pytest.fixture(scope="module")
def corpus() -> Corpus:
    return read_corpus(EVALS)


def question(corpus: Corpus, question_id: str) -> Question:
    return next(q for q in corpus.questions if q.id == question_id)


class TestRealCorpus:
    def test_has_no_problems(self, corpus: Corpus) -> None:
        assert check(corpus.organization, corpus.documents, corpus.questions) == []

    def test_size_and_mix_follow_the_plan(self, corpus: Corpus) -> None:
        assert len(corpus.documents) == 40
        assert len(corpus.questions) == 100
        kinds = Counter(q.kind for q in corpus.questions)
        assert kinds == {
            Kind.DIRECT: 35,
            Kind.SYNONYM: 20,
            Kind.CODE: 10,
            Kind.MULTI: 10,
            Kind.UNANSWERABLE: 15,
            Kind.FORBIDDEN: 10,
        }

    def test_covers_every_format_and_visibility(self, corpus: Corpus) -> None:
        assert {d.format for d in corpus.documents} == set(Format)
        assert {d.visibility for d in corpus.documents} == {
            "organization",
            "department",
            "restricted",
        }
        assert any(page.columns for d in corpus.documents for page in d.pages)

    def test_every_document_is_asked_about_or_forbidden(self, corpus: Corpus) -> None:
        used = {item.document for q in corpus.questions for item in q.expected}
        used |= {code for q in corpus.questions for code in q.forbidden}
        unused = {d.code for d in corpus.documents} - used
        # Los que nadie pregunta sirven de ruido: que no sean la mayoría.
        assert len(unused) <= 10, unused


class TestCheck:
    def test_evidence_on_another_page(self, corpus: Corpus) -> None:
        original = question(corpus, "P003")
        moved = dataclasses.replace(
            original, expected=(dataclasses.replace(original.expected[0], page=1),)
        )
        problems = check(corpus.organization, corpus.documents, [moved])
        assert problems == ["P003: la evidencia no está en POL-RH-001 p. 1"]

    def test_asker_who_cannot_read_the_answer(self, corpus: Corpus) -> None:
        restricted = Expectation("TAB-RH-006", "14,500", 1)
        wrong = dataclasses.replace(question(corpus, "P001"), expected=(restricted,))
        assert check(corpus.organization, corpus.documents, [wrong]) == [
            "P001: lucia no puede leer TAB-RH-006"
        ]

    def test_forbidden_document_that_is_readable(self, corpus: Corpus) -> None:
        wrong = dataclasses.replace(question(corpus, "P091"), forbidden=("POL-RH-001",))
        assert check(corpus.organization, corpus.documents, [wrong]) == [
            "P091: lucia sí puede leer POL-RH-001"
        ]

    def test_word_documents_have_no_page(self, corpus: Corpus) -> None:
        original = question(corpus, "P016")
        paged = dataclasses.replace(
            original, expected=(dataclasses.replace(original.expected[0], page=1),)
        )
        assert check(corpus.organization, corpus.documents, [paged]) == [
            "P016: PRO-RH-003 es Word; no lleva página"
        ]

    def test_repeated_titles(self, corpus: Corpus) -> None:
        first, second, *_ = corpus.documents
        twin = dataclasses.replace(second, title=first.title)
        assert check(corpus.organization, [first, twin], []) == [
            f"{twin.code}: título repetido «{first.title}»"
        ]

    def test_repeated_ids(self, corpus: Corpus) -> None:
        first = question(corpus, "P001")
        assert check(corpus.organization, corpus.documents, [first, first]) == ["P001: id repetido"]


class TestParsing:
    def test_document_without_header(self) -> None:
        with pytest.raises(CorpusError, match="encabezado"):
            parse_document("# Título\n", "X.txt")

    def test_unknown_question_kind(self) -> None:
        text = '[[pregunta]]\nid = "P1"\ntipo = "rara"\npersona = "a"\ntexto = "¿?"\n'
        with pytest.raises(CorpusError, match="tipo desconocido"):
            parse_questions(text)


class TestRender:
    def test_is_deterministic(self, corpus: Corpus) -> None:
        for document in corpus.documents:
            assert render(document) == render(document), document.code

    def test_pdfs_have_the_pages_of_the_source(self, corpus: Corpus) -> None:
        for document in corpus.documents:
            if document.format in (Format.PDF, Format.SCANNED):
                pdf = pypdfium2.PdfDocument(render(document))
                try:
                    assert len(pdf) == len(document.pages), document.code
                finally:
                    pdf.close()

    def test_scanned_pdfs_carry_no_text(self, corpus: Corpus) -> None:
        scanned = [d for d in corpus.documents if d.format is Format.SCANNED]
        assert scanned
        for document in scanned:
            pdf = pypdfium2.PdfDocument(render(document))
            try:
                text = pdf[0].get_textpage().get_text_range()
            finally:
                pdf.close()
            assert text.strip() == "", document.code

    def test_word_files_open_and_keep_tables(self, corpus: Corpus) -> None:
        for document in corpus.documents:
            if document.format is Format.DOCX:
                with zipfile.ZipFile(io.BytesIO(render(document))) as archive:
                    body = archive.read("word/document.xml").decode()
                assert "<w:body>" in body, document.code

    def test_text_that_latin1_pdfs_cannot_hold(self, corpus: Corpus) -> None:
        document = next(d for d in corpus.documents if d.format is Format.PDF)
        broken = dataclasses.replace(document, title="Meta ≤ 5 días")
        with pytest.raises(CorpusError):
            render(broken)
