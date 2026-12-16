"""Almacenamiento de archivos en disco local (desarrollo y pruebas)."""

import shutil
from pathlib import Path
from typing import BinaryIO


class LocalFileStorage:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    def _path(self, key: str) -> Path:
        path = (self.base_dir / key).resolve()
        if self.base_dir.resolve() not in path.parents:
            raise ValueError("Clave de archivo fuera del almacén.")
        return path

    def save(self, key: str, source: BinaryIO) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".parcial")
        with partial.open("wb") as target:
            shutil.copyfileobj(source, target)
        partial.replace(path)

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def key_for(sha256: str) -> str:
    """Repartidos en carpetas por los dos primeros caracteres del hash."""
    return f"{sha256[:2]}/{sha256}"
