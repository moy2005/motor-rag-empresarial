"""Almacenamiento de archivos en disco local (desarrollo y pruebas)."""

import contextlib
import io
import shutil
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

# Copias que se pueden volver a generar: imágenes de página y Word convertido a PDF.
DERIVED = "derivados"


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
        # Nombre único: dos peticiones pueden guardar lo mismo a la vez.
        partial = path.with_name(f"{path.name}.{uuid4().hex}.parcial")
        with partial.open("wb") as target:
            shutil.copyfileobj(source, target)
        partial.replace(path)

    def open(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        """También borra lo que se generó de él: es el mismo contenido."""
        self._path(key).unlink(missing_ok=True)
        shutil.rmtree(self._path(f"{DERIVED}/{key}"), ignore_errors=True)

    def read_derived(self, key: str, name: str) -> bytes | None:
        try:
            return self._path(f"{DERIVED}/{key}/{name}").read_bytes()
        except FileNotFoundError:
            return None

    def save_derived(self, key: str, name: str, data: bytes) -> None:
        self.save(f"{DERIVED}/{key}/{name}", io.BytesIO(data))
        if not self.exists(key):
            # Se eliminó el documento mientras se generaba: no debe quedar una copia.
            with contextlib.suppress(OSError):
                shutil.rmtree(self._path(f"{DERIVED}/{key}"))


def key_for(sha256: str) -> str:
    """Repartidos en carpetas por los dos primeros caracteres del hash."""
    return f"{sha256[:2]}/{sha256}"
