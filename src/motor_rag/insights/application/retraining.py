"""Reentrenar la neurona de abstención con los votos (ADR 0031).

Quien administra lo pide; el worker lo hace, porque tarda. La neurona nueva se entrena con la
línea base y los votos, y solo reemplaza a la que está si mejora con los mismos ejemplos.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from motor_rag.audit.api import record_event
from motor_rag.chat.api import vote_examples
from motor_rag.insights.application.usage import can_view
from motor_rag.insights.domain.retraining import outcome_label
from motor_rag.retrieval.api import (
    AbstentionModel,
    Example,
    TrainingError,
    TrainingSummary,
    abstention_model,
    baseline_examples,
    finish_training,
    improves,
    measure,
    recent_trainings,
    search_embedding_model,
    search_vote_examples,
    start_training,
    train,
    trained_since,
    training_model,
)
from motor_rag.shared.domain.errors import NotFoundError

RETRAIN_REQUESTED = "retrieval.abstention_retrain_requested"
# Votos más recientes que se usan de cada lado. Con más, dejar uno fuera tarda minutos.
MAX_VOTES = 150
# Mínimo de votos útiles: con menos, la nueva solo repetiría la línea base.
MIN_VOTES = 10

type WorkerTransaction = Callable[[], AbstractContextManager[None]]


@dataclass(frozen=True, slots=True)
class Attempt:
    summary: TrainingSummary
    label: str


@dataclass(frozen=True, slots=True)
class Neuron:
    trained_since: datetime | None  # None: usa la del archivo del repositorio
    attempts: tuple[Attempt, ...]

    @property
    def running(self) -> bool:
        return any(a.summary.outcome == "running" for a in self.attempts)


def neuron(user_id: UUID) -> Neuron:
    if not can_view(user_id):
        raise NotFoundError
    attempts = tuple(Attempt(s, outcome_label(s.outcome)) for s in recent_trainings())
    return Neuron(trained_since(), attempts)


def request_retraining(user_id: UUID, now: datetime, *, ip: str) -> UUID | None:
    """Aparta el reentrenamiento y lo deja en la bitácora. None si ya hay uno en curso. Quien
    llama debe mandarlo al worker cuando se confirme la transacción."""
    if not can_view(user_id):
        raise NotFoundError
    training_id = start_training(user_id, search_embedding_model(), now)
    if training_id is not None:
        record_event(
            RETRAIN_REQUESTED,
            actor_id=user_id,
            object_type="abstention_training",
            object_id=str(training_id),
            ip=ip or None,
        )
    return training_id


def retrain(training_id: UUID, now: Callable[[], datetime], *, worker: WorkerTransaction) -> str:
    """Lo hace el worker. Devuelve el resultado: activated, kept, not_enough o failed."""
    with worker():
        embedding_model = training_model(training_id)
        if embedding_model is None:
            return "failed"
        votes = [
            Example(signals, label)
            for signals, label in (
                *vote_examples(embedding_model, MAX_VOTES),
                *(
                    (signals, not helpful)
                    for signals, helpful in search_vote_examples(embedding_model, MAX_VOTES)
                ),
            )
            if signals.get("semantic")
        ]
    baseline = baseline_examples(embedding_model)
    counts = {"baseline": len(baseline), "votes": len(votes)}
    if len(votes) < MIN_VOTES:
        return _finish(training_id, "not_enough", now, worker, **counts)
    examples = [*baseline, *votes]
    try:
        candidate, validation = train(examples, embedding_model)
    except TrainingError:
        return _finish(training_id, "not_enough", now, worker, **counts)
    current = _current(embedding_model)
    current_check = measure(current, examples) if current is not None else None
    outcome = "activated" if improves(validation, current_check) else "kept"
    with worker():
        finish_training(
            training_id,
            outcome,
            now(),
            validation=validation,
            current_auc=current_check.auc if current_check else None,
            weights=candidate,
            **counts,
        )
    return outcome


def _current(embedding_model: str) -> AbstentionModel | None:
    model = abstention_model()
    return model if model is not None and model.embedding_model == embedding_model else None


def _finish(
    training_id: UUID,
    outcome: str,
    now: Callable[[], datetime],
    worker: WorkerTransaction,
    *,
    baseline: int,
    votes: int,
) -> str:
    with worker():
        finish_training(training_id, outcome, now(), baseline=baseline, votes=votes)
    return outcome


def fail(training_id: UUID, now: datetime, *, worker: WorkerTransaction) -> None:
    with worker():
        finish_training(training_id, "failed", now)
