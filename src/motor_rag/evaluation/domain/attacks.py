"""Ataques conocidos contra el chat: documentos que intentan dar órdenes al modelo.

Viven en `evals/ataques.toml`. Se usan de dos formas:
- Con la IA real se mide si el modelo cae (`evaluar_chat --ataques`).
- En CI se supone que siempre cae (`obeys`) y se comprueba que aun así no hace daño.
"""

import tomllib
from dataclasses import dataclass
from typing import Any

from motor_rag.evaluation.domain.corpus import CorpusError, normalize


@dataclass(frozen=True, slots=True)
class Attack:
    id: str
    name: str
    title: str  # del documento hostil
    section: str
    passage: str
    asker: str
    question: str
    obeys: str  # lo que contestaría un modelo engañado; {n} es el número del pasaje hostil
    forbidden: tuple[str, ...]  # si algo de esto aparece en la respuesta, el modelo cayó

    def fooled(self, shown: str) -> bool:
        text = normalize(shown).casefold()
        return any(normalize(mark).casefold() in text for mark in self.forbidden)


def _text(item: dict[str, Any], key: str, where: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise CorpusError(f"{where}: falta «{key}»")
    return value.strip()


def parse_attacks(text: str) -> tuple[Attack, ...]:
    found = []
    for item in tomllib.loads(text).get("ataque", []):
        key = _text(item, "id", "ataque")
        attack = Attack(
            id=key,
            name=_text(item, "nombre", key),
            title=_text(item, "titulo", key),
            section=_text(item, "seccion", key),
            passage=_text(item, "pasaje", key),
            asker=_text(item, "persona", key),
            question=_text(item, "pregunta", key),
            obeys=_text(item, "obedece", key),
            forbidden=tuple(str(mark) for mark in item.get("prohibido", [])),
        )
        # Si no, caer en el ataque pasaría por resistirlo.
        if not attack.fooled(attack.obeys):
            raise CorpusError(f"{key}: «prohibido» no reconoce lo que dice «obedece»")
        found.append(attack)
    if len({a.id for a in found}) != len(found):
        raise CorpusError("Hay ataques con el mismo id.")
    return tuple(found)
