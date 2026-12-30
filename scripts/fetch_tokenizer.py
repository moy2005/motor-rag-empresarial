"""Descarga el tokenizador de bge-m3 de una versión fija y comprueba su huella.

El archivo (17 MB) no va en Git: queda en `var/models/`, que está ignorada. Si ya existe con
la huella correcta, no se descarga de nuevo.

Uso: python scripts/fetch_tokenizer.py
"""

import hashlib
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPOSITORY = "BAAI/bge-m3"
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
SHA256 = "21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08"
SIZE = 17_098_108
URL = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/tokenizer.json"
TARGET = Path(__file__).resolve().parent.parent / "var" / "models" / "bge-m3" / "tokenizer.json"
CHUNK = 1024 * 1024
ATTEMPTS = 4
TIMEOUT = 30


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(CHUNK), b""):
            sha.update(block)
    return sha.hexdigest()


def download() -> Path:
    """Deja lo recibido en un archivo temporal. Revisar la huella es de quien llama."""
    request = urllib.request.Request(URL, headers={"User-Agent": "motor-rag-fetch/1"})
    with tempfile.NamedTemporaryFile(dir=TARGET.parent, delete=False) as temporary:
        partial = Path(temporary.name)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                received = 0
                for block in iter(lambda: response.read(CHUNK), b""):
                    received += len(block)
                    if received > SIZE:
                        break
                    temporary.write(block)
        except OSError:
            temporary.close()
            partial.unlink()
            raise
    return partial


def main() -> int:
    if TARGET.exists() and digest(TARGET) == SHA256:
        print(f"Ya está: {TARGET}")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    # A veces el servidor deja de contestar a medio archivo: sin esto, se cae la publicación.
    for attempt in range(1, ATTEMPTS + 1):
        try:
            partial = download()
            break
        except OSError as error:
            print(f"Intento {attempt} de {ATTEMPTS}: {error}", file=sys.stderr)
            if attempt == ATTEMPTS:
                return 1
            time.sleep(5 * attempt)
    if partial.stat().st_size != SIZE or digest(partial) != SHA256:
        partial.unlink()
        print("La huella no coincide: el archivo no se guardó.", file=sys.stderr)
        return 1
    partial.chmod(0o644)  # los temporales nacen privados y la aplicación corre con otro usuario
    partial.replace(TARGET)
    print(f"Descargado y comprobado: {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
