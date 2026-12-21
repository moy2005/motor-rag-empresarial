"""`entrenar_abstencion`: lee un reporte de `evaluar` y escribe pesos que la búsqueda acepta."""

import json
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from motor_rag.retrieval.api import AbstentionModel


def report(path: Path, model: object = "cloudflare/@cf/baai/bge-m3") -> Path:
    rows = []
    for i in range(30):
        unanswered = i < 8
        rows.append(
            {
                "id": f"P{i:03}",
                "tipo": "sin_respuesta" if unanswered else "directa",
                "senales": {
                    "semantic": i != 29,  # sin IA: no entra al entrenamiento
                    "semantic_top": (0.3 if unanswered else 0.6) + i / 200,
                    "semantic_gap": 0.05,
                    "lexical_top": 0.1 if unanswered else 0.8,
                },
            }
        )
    path.write_text(json.dumps({"modelo": model, "detalle": rows}), encoding="utf-8")
    return path


def test_writes_weights_the_search_accepts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "pesos.json"
    saved = tmp_path / "ejemplos.json"
    call_command(
        "entrenar_abstencion",
        entrada=str(report(tmp_path / "r.json")),
        salida=str(target),
        ejemplos=str(saved),
    )
    written = json.loads(target.read_text(encoding="utf-8"))
    model = AbstentionModel.from_dict(written["modelo"])
    assert model.embedding_model == "cloudflare/@cf/baai/bge-m3"
    assert written["validacion"]["con_respuesta"] == 21
    assert written["validacion"]["sin_respuesta"] == 8
    assert "detecta 8 de 8 sin respuesta" in capsys.readouterr().out
    baseline = json.loads(saved.read_text(encoding="utf-8"))
    assert baseline["modelo_de_vectores"] == "cloudflare/@cf/baai/bge-m3"
    assert len(baseline["ejemplos"]) == 29
    assert sum(row["sin_respuesta"] for row in baseline["ejemplos"]) == 8


def test_refuses_reports_without_the_vector_model(tmp_path: Path) -> None:
    with pytest.raises(CommandError, match="modelo de vectores"):
        call_command(
            "entrenar_abstencion",
            entrada=str(report(tmp_path / "r.json", model=None)),
            salida=str(tmp_path / "p.json"),
            ejemplos=str(tmp_path / "e.json"),
        )
    assert not (tmp_path / "p.json").exists()


def test_refuses_unreadable_reports(tmp_path: Path) -> None:
    broken = tmp_path / "r.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(CommandError, match="No pude leer"):
        call_command("entrenar_abstencion", entrada=str(broken), salida=str(tmp_path / "p.json"))
