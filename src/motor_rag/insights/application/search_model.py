"""Cambiar de modelo de vectores sin detener la búsqueda, desde el panel de operación
(ADR 0032). Solo quien administra la plataforma; cada paso queda en la bitácora."""

from dataclasses import dataclass
from uuid import UUID

from motor_rag.ai.api import EmbeddingModel, embedding_choices
from motor_rag.ingestion.api import (
    Coverage,
    SwitchError,
    activate_candidate_model,
    active_embedding_model,
    candidate_embedding_model,
    embedding_coverage,
    prepare_embedding_model,
)
from motor_rag.insights.application.usage import can_view
from motor_rag.insights.domain.usage import model_label
from motor_rag.shared.domain.errors import NotFoundError

__all__ = ["SearchModel", "SwitchError", "prepare", "search_model", "stop_preparing", "switch"]


@dataclass(frozen=True, slots=True)
class SearchModel:
    active: str
    candidate: str | None
    coverage: Coverage | None
    # (valor, etiqueta) de los que se pueden preparar: ni el activo ni el candidato.
    options: tuple[tuple[str, str], ...]


def _check(user_id: UUID) -> None:
    if not can_view(user_id):
        raise NotFoundError


def search_model(user_id: UUID) -> SearchModel:
    _check(user_id)
    active, candidate = active_embedding_model(), candidate_embedding_model()
    options = tuple(
        (m.name, model_label(m.name)) for m in embedding_choices() if m not in (active, candidate)
    )
    return SearchModel(
        active=model_label(active.name),
        candidate=model_label(candidate.name) if candidate else None,
        coverage=embedding_coverage(user_id, candidate) if candidate else None,
        options=options,
    )


def _model(name: str) -> EmbeddingModel:
    found = next((m for m in embedding_choices() if m.name == name), None)
    if found is None or found == active_embedding_model():
        raise NotFoundError
    return found


def prepare(user_id: UUID, name: str, *, ip: str) -> str:
    """Empieza a preparar ese modelo. Devuelve su nombre para mostrar."""
    _check(user_id)
    model = _model(name)
    prepare_embedding_model(user_id, model, ip=ip)
    return model_label(model.name)


def stop_preparing(user_id: UUID, *, ip: str) -> None:
    _check(user_id)
    prepare_embedding_model(user_id, None, ip=ip)


def switch(user_id: UUID, *, ip: str) -> str:
    """La búsqueda pasa al modelo preparado. Lanza `SwitchError` si todavía no está listo."""
    _check(user_id)
    return model_label(activate_candidate_model(user_id, ip=ip).name)
