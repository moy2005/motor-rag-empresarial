"""Entrenamiento de la neurona de abstención."""

import pytest

from motor_rag.retrieval.domain.training import (
    Example,
    TrainingError,
    Validation,
    choose_threshold,
    improves,
    measure,
    train,
)

MODEL = "cloudflare/@cf/baai/bge-m3"


def example(top: float, unanswerable: bool, gap: float = 0.05, lexical: float = 0.5) -> Example:
    return Example({"semantic_top": top, "semantic_gap": gap, "lexical_top": lexical}, unanswerable)


def separable() -> list[Example]:
    answered = [example(0.6 + i / 100, False, lexical=0.8) for i in range(20)]
    unanswered = [example(0.3 + i / 100, True, lexical=0.1) for i in range(8)]
    return answered + unanswered


def test_learns_a_clear_rule() -> None:
    model, check = train(separable(), MODEL)
    assert (check.caught, check.unanswerable) == (8, 8)
    assert (check.false_alarms, check.answerable) == (0, 20)
    assert check.auc == 1.0
    assert model.embedding_model == MODEL
    assert model.probability({"semantic_top": 0.3, "semantic_gap": 0.05, "lexical_top": 0.1}) > (
        model.threshold
    )
    assert model.probability({"semantic_top": 0.8, "semantic_gap": 0.05, "lexical_top": 0.8}) < (
        model.threshold
    )


def test_same_data_same_weights() -> None:
    assert train(separable(), MODEL) == train(separable(), MODEL)


def test_threshold_respects_the_false_alarm_cap() -> None:
    labels = [True] * 5 + [False] * 40
    # Tres con respuesta puntúan alto; con 40, se permiten 2 falsas alarmas. Bajar a 0.75
    # detectaría lo mismo con 3 falsas alarmas: se queda en 0.8.
    scores = [0.9, 0.8, 0.7, 0.6, 0.2] + [0.95, 0.85, 0.75] + [0.1] * 37
    threshold, caught, false = choose_threshold(scores, labels)
    assert (caught, false) == (2, 2)
    assert 0.79 < threshold <= 0.8


def test_needs_both_kinds_of_question() -> None:
    with pytest.raises(TrainingError, match="al menos 5"):
        train([example(0.5, False) for _ in range(20)] + [example(0.2, True)], MODEL)


def test_refuses_when_nothing_is_caught() -> None:
    with pytest.raises(TrainingError, match="ningún umbral"):
        choose_threshold([0.9] * 10 + [0.1] * 5, [False] * 10 + [True] * 5)


def test_measure_scores_a_trained_neuron_with_its_threshold() -> None:
    model, _ = train(separable(), MODEL)
    check = measure(model, separable())
    assert (check.unanswerable, check.answerable) == (sum(e.unanswerable for e in separable()), 20)
    assert check.auc == pytest.approx(1.0)
    assert check.false_alarms == 0


def test_measure_needs_both_kinds() -> None:
    model, _ = train(separable(), MODEL)
    with pytest.raises(TrainingError):
        measure(model, [e for e in separable() if e.unanswerable])


@pytest.mark.parametrize(
    ("candidate", "current", "expected"),
    [
        (Validation(5, 10, 0, 40, 0.9), None, True),
        (Validation(5, 10, 0, 40, 0.5), None, False),
        (Validation(5, 10, 0, 40, 0.9), Validation(5, 10, 0, 40, 0.8), True),
        (Validation(5, 10, 0, 40, 0.8), Validation(5, 10, 0, 40, 0.8), False),
        (Validation(5, 10, 3, 40, 0.95), Validation(5, 10, 0, 40, 0.8), False),
    ],
)
def test_only_a_better_neuron_replaces_the_current_one(
    candidate: Validation, current: Validation | None, expected: bool
) -> None:
    assert improves(candidate, current) is expected
