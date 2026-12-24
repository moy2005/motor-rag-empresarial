"""Conteo de tokens igual al de bge-m3 (archivo de `scripts/fetch_tokenizer.py`).

`Tokenizer` de Hugging Face ocupa cerca de 300 MB con este modelo y no cabe en los 512 MB del
contenedor único (ADR 0039). Aquí se usa solo para limpiar el texto y separar palabras; la
partición de cada palabra (Unigram) se calcula aparte con una tabla de unos 65 MB. Una prueba
compara los dos resultados.
"""

import json
from collections.abc import Callable
from functools import cache, lru_cache
from itertools import pairwise
from pathlib import Path

from django.conf import settings
from tokenizers import PreTokenizedString, Token, Tokenizer

UNKNOWN_PENALTY = 10.0  # la misma que usa Hugging Face
# Una «palabra» más larga (texto sin espacios) no se repite: guardarla solo gastaría memoria.
CACHED_LETTERS = 64
CACHED_WORDS = 20_000

type Cuts = tuple[int, ...]


class TokenizerMissingError(RuntimeError):
    def __init__(self, path: Path) -> None:
        super().__init__(
            f"Falta el tokenizador en {path}. Corre: python scripts/fetch_tokenizer.py"
        )


def unigram(scores: dict[str, float]) -> Callable[[str], Cuts]:
    """Devuelve dónde se corta cada palabra: la partición con mejor puntaje (Viterbi). Las letras
    desconocidas seguidas forman un solo token."""
    unknown = min(scores.values()) - UNKNOWN_PENALTY
    longest = max(map(len, scores))

    def cut(word: str) -> Cuts:
        size = len(word)
        best = [float("-inf")] * (size + 1)
        best[0] = 0.0
        came_from = [0] * (size + 1)
        is_unknown = [False] * (size + 1)
        for start in range(size):
            for end in range(start + 1, min(size, start + longest) + 1):
                score = scores.get(word[start:end])
                if score is not None and best[start] + score > best[end]:
                    best[end], came_from[end] = best[start] + score, start
                    is_unknown[end] = False
            end = start + 1
            if word[start] not in scores and best[start] + unknown > best[end]:
                best[end], came_from[end], is_unknown[end] = best[start] + unknown, start, True
        cuts = [size]
        end = size
        while end:
            start = came_from[end]
            if not (start and is_unknown[end] and is_unknown[start]):
                cuts.append(start)
            end = start
        return tuple(reversed(cuts))

    return cut


class BgeM3Tokens:
    """`TokenCounter` sin tokens especiales: cuenta solo el texto."""

    def __init__(self, path: Path) -> None:
        if not path.is_file():
            raise TokenizerMissingError(path)
        definition = json.loads(path.read_bytes())
        self._cut = unigram(dict(definition["model"]["vocab"]))
        self._cached_cut = lru_cache(CACHED_WORDS)(self._cut)
        # Sin el vocabulario, que es lo que pesa: quedan la limpieza y la separación en palabras.
        definition |= {"model": {"type": "WordLevel", "vocab": {"?": 0}, "unk_token": "?"}}
        definition |= {"added_tokens": [], "post_processor": None}
        shell = Tokenizer.from_str(json.dumps(definition))
        self._normalizer, self._splitter = shell.normalizer, shell.pre_tokenizer

    def _cuts(self, word: str) -> Cuts:
        return self._cached_cut(word) if len(word) <= CACHED_LETTERS else self._cut(word)

    def count(self, text: str) -> int:
        words = self._splitter.pre_tokenize_str(self._normalizer.normalize_str(text))
        return sum(len(self._cuts(word)) - 1 for word, _ in words)

    def offsets(self, text: str) -> list[tuple[int, int]]:
        """Dónde empieza y termina cada token en el texto original, no en el limpio."""
        pending = PreTokenizedString(text)
        pending.normalize(self._normalizer.normalize)
        self._splitter.pre_tokenize(pending)
        pending.tokenize(self._tokens)
        return list(pending.to_encoding().offsets)

    def _tokens(self, word: str) -> list[Token]:
        # Hugging Face mide las posiciones en bytes.
        cuts = self._cuts(word)
        pieces = [word[start:end] for start, end in pairwise(cuts)]
        tokens, position = [], 0
        for piece in pieces:
            end = position + len(piece.encode())
            tokens.append(Token(0, piece, (position, end)))
            position = end
        return tokens

    def windows(self, text: str, size: int) -> list[str]:
        offsets = self.offsets(text)
        if len(offsets) <= size:
            return [text]
        starts = [0] + [offsets[i][0] for i in range(size, len(offsets), size)]
        ends = [*starts[1:], len(text)]
        return [text[start:end] for start, end in zip(starts, ends, strict=True)]


@cache
def token_counter() -> BgeM3Tokens:
    return BgeM3Tokens(Path(settings.TOKENIZER_PATH))
