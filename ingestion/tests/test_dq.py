"""Tests for the pure data-quality helpers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

import ingestion.dq as dq
from ingestion.dq import CheckResult, evaluate_freshness, evaluate_volume, summarize


def _freshness(hours: float) -> CheckResult:
    now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    return evaluate_freshness(now - timedelta(hours=hours), now=now, freshness_hours=24)


def test_freshness_passes_at_threshold() -> None:
    assert _freshness(24).status == "pass"


def test_freshness_warns_when_older_than_threshold() -> None:
    assert _freshness(25).status == "warn"


def test_freshness_fails_when_older_than_three_times_threshold() -> None:
    assert _freshness(73).status == "fail"


def test_volume_needs_minimum_history() -> None:
    result = evaluate_volume([100, 110], 105, min_history=5)

    assert result.status == "pass"
    assert result.details["reason"] == "insufficient history"


def test_volume_stable_history_passes() -> None:
    result = evaluate_volume([100, 102, 98, 101, 99, 100], 100, min_history=5)

    assert result.status == "pass"
    assert abs(result.details["z_score"]) < 3


def test_volume_spike_fails() -> None:
    result = evaluate_volume([100, 100, 100, 100, 100], 500, min_history=5)

    assert result.status == "fail"
    assert result.details["z_score"] == "inf"


def test_volume_drop_fails() -> None:
    result = evaluate_volume([100, 104, 96, 102, 98, 100], 5, min_history=5)

    assert result.status == "fail"
    assert result.details["z_score"] < -3


def test_summarize_counts_statuses() -> None:
    summary = summarize(
        [
            CheckResult(check_name="a", layer="core", status="pass"),
            CheckResult(check_name="b", layer="core", status="warn"),
            CheckResult(check_name="c", layer="core", status="fail"),
        ]
    )

    assert summary["status"] == "failed"
    assert summary["counts"] == {"pass": 1, "warn": 1, "fail": 1}


def _patch_runner(monkeypatch: pytest.MonkeyPatch, results: list[CheckResult]) -> None:
    monkeypatch.setattr(
        dq,
        "get_settings",
        lambda: SimpleNamespace(transform_url="postgresql://unused"),
    )

    def fake_run(self: dq.DataQualityRunner) -> list[CheckResult]:
        return list(results)

    monkeypatch.setattr(dq.DataQualityRunner, "run", fake_run)


def test_main_exits_zero_when_only_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(
        monkeypatch,
        [CheckResult(check_name="warn_only", layer="core", status="warn")],
    )

    assert dq.main(["--no-persist"]) == 0


def test_main_exits_nonzero_when_any_check_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(
        monkeypatch,
        [CheckResult(check_name="boom", layer="core", status="fail")],
    )

    assert dq.main(["--no-persist"]) == 1
