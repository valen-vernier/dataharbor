"""Guardrails for the local pipeline entrypoint."""

from pathlib import Path


def test_pipeline_target_does_not_swallow_dq_failures() -> None:
    makefile = Path(__file__).resolve().parents[1] / "Makefile"
    recipe = makefile.read_text(encoding="utf-8")

    assert "$(PY) -m ingestion.dq --all" in recipe
    assert "ingestion.dq --all || true" not in recipe
