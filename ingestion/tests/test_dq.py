"""Tests for the pure data-quality helpers."""

from __future__ import annotations

from ingestion.dq import CheckResult, evaluate_volume, summarize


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
