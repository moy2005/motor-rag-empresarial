"""Conteo de tokens con el tokenizador real de bge-m3 (descargado con
`scripts/fetch_tokenizer.py`)."""

from functools import cache
from pathlib import Path

from django.conf import settings
from tokenizers import Tokenizer


class TokenizerMissingError(RuntimeError):
    def __init__(self, path: Path) -> None:
        super().__init__(
            f"Falta el tokenizador en {path}. Corre: python scripts/fetch_tokenizer.py"
        )


class BgeM3Tokens:
    """`TokenCounter` sin tokens especiales: cuenta solo el texto."""

    def __init__(self, path: Path) -> None:
        if not path.is_file():
            raise TokenizerMissingError(path)
        self._tokenizer = Tokenizer.from_file(str(path))
        self._tokenizer.no_truncation()
        self._tokenizer.no_padding()

    def count(self, text: str) -> int:
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)

    def windows(self, text: str, size: int) -> list[str]:
        offsets = self._tokenizer.encode(text, add_special_tokens=False).offsets
        if len(offsets) <= size:
            return [text]
        starts = [0] + [offsets[i][0] for i in range(size, len(offsets), size)]
        ends = [*starts[1:], len(text)]
        return [text[start:end] for start, end in zip(starts, ends, strict=True)]


@cache
def token_counter() -> BgeM3Tokens:
    return BgeM3Tokens(Path(settings.TOKENIZER_PATH))
