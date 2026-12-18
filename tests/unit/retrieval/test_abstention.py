"""La neurona de abstención: cálculo, validación de pesos y los pesos que se entregan."""

import json
from dataclasses import replace

import pytest

from motor_rag.retrieval.api import (
    ABSTENTION_FEATURES,
    ABSTENTION_WEIGHTS,
    AbstentionModel,
    AbstentionModelError,
    Signals,
    sigmoid,
)
from motor_rag.retrieval.infrastructure.abstention import abstention_model

MODEL = "cloudflare/@cf/baai/bge-m3"


def signals(top: float, gap: float = 0.05, lexical: float = 0.5, semantic: bool = True) -> Signals:
    return Signals(
        semantic=semantic,
        semantic_top=top,
        semantic_gap=gap,
        semantic_mean=top - 0.1,
        lexical_top=lexical,
        lexical_count=10,
        code_count=0,
        query_codes=0,
        query_words=6,
        agreement=0.5,
        first_in_both=True,
        fused_top=0.03,
    )


def model(threshold: float = 0.5) -> AbstentionModel:
    return AbstentionModel(
        embedding_model=MODEL,
        features=ABSTENTION_FEATURES,
        mean=(0.6, 0.07, 0.6),
        scale=(0.1, 0.07, 0.4),
        weights=(-1.0, -0.5, -0.5),
        bias=-1.0,
        threshold=threshold,
    )


def test_sigmoid_never_overflows() -> None:
    assert sigmoid(0) == 0.5
    assert sigmoid(-1000) == 0.0
    assert sigmoid(1000) == 1.0


def test_less_similar_means_more_likely_unanswered() -> None:
    probability = [model().probability(signals(top).as_dict()) for top in (0.3, 0.5, 0.7, 0.9)]
    assert probability == sorted(probability, reverse=True)
    assert model().abstains(signals(0.2), MODEL)
    assert not model().abstains(signals(0.9), MODEL)


def test_only_with_semantic_search_and_the_same_vectors() -> None:
    assert not model().abstains(signals(0.2, semantic=False), MODEL)
    assert not model().abstains(signals(0.2), "fake/palabras-1024")


def test_weights_round_trip() -> None:
    assert AbstentionModel.from_dict(model().to_dict()) == model()


@pytest.mark.parametrize(
    "change",
    [
        {"features": ("semantic_top", "no_existe", "lexical_top")},
        {"weights": (1.0, 2.0)},
        {"scale": (0.1, 0.0, 0.4)},
        {"threshold": 1.0},
        {"bias": float("nan")},
    ],
)
def test_bad_weights_are_rejected(change: dict[str, object]) -> None:
    with pytest.raises(AbstentionModelError):
        replace(model(), **change)  # type: ignore[arg-type]


def test_unreadable_weights() -> None:
    with pytest.raises(AbstentionModelError, match="ilegibles"):
        AbstentionModel.from_dict({"senales": ["semantic_top"]})


def test_shipped_weights_are_valid_and_sensible() -> None:
    data = json.loads(ABSTENTION_WEIGHTS.read_text(encoding="utf-8"))
    loaded = abstention_model()
    assert loaded == AbstentionModel.from_dict(data["modelo"])
    assert loaded.embedding_model == MODEL
    # Un pasaje más parecido nunca hace más probable que nada responda.
    assert loaded.weights[loaded.features.index("semantic_top")] < 0
    check = data["validacion"]
    assert check["metodo"] == "dejando una fuera"
    assert check["falsas_alarmas"] <= 0.05 * check["con_respuesta"]
