"""«¿Te sirvió?»: qué se guarda de una opinión."""

import pytest

from motor_rag.chat.domain.feedback import MAX_COMMENT, Reason, Vote, unanswerable, vote_of


def test_the_reason_only_counts_if_it_did_not_help() -> None:
    assert vote_of(helpful=True, reason=Reason.WRONG, comment="sobra") == Vote(True)
    assert vote_of(helpful=False, reason=Reason.WRONG) == Vote(False, Reason.WRONG)
    assert not vote_of(helpful=False).explained


def test_a_comment_alone_is_another_reason() -> None:
    vote = vote_of(helpful=False, comment="  faltó   el anexo ")
    assert vote == Vote(False, Reason.OTHER, "faltó el anexo")
    assert len(vote_of(helpful=False, comment="x" * 900).comment) == MAX_COMMENT


@pytest.mark.parametrize(
    ("helpful", "reason", "expected"),
    [
        (True, None, False),
        (False, Reason.OFF_TOPIC, True),
        (False, Reason.INCOMPLETE, None),
        (False, Reason.WRONG, None),
        (False, Reason.OTHER, None),
        (False, None, None),
    ],
)
def test_what_a_vote_teaches_the_neuron(
    helpful: bool, reason: Reason | None, expected: bool | None
) -> None:
    assert unanswerable(helpful, reason) is expected
