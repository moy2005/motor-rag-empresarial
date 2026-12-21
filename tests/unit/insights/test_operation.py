"""Panel de operación: cómo se arman las cifras (ADR 0029)."""

from datetime import UTC, datetime, timedelta

import pytest

from motor_rag.ingestion.api import RETRYABLE, ErrorCode, Failures, OpenJobs, QueueStatus, Stage
from motor_rag.insights.domain.operation import CAUSE_LABELS, OPEN_ORDER, build_operation

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
QUEUE = QueueStatus({"ingestion": 3, "default": 1}, 2)


def test_every_cause_has_a_label() -> None:
    assert set(CAUSE_LABELS) == set(ErrorCode)


def test_open_stages_follow_the_pipeline() -> None:
    assert set(OPEN_ORDER) == {s for s in Stage if not s.is_terminal}


def test_only_causes_outside_the_file_are_retryable() -> None:
    assert ErrorCode.AI_QUOTA in RETRYABLE
    for code in (ErrorCode.UNREADABLE_PDF, ErrorCode.FILE_TOO_LARGE, ErrorCode.VERSION_GONE):
        assert code not in RETRYABLE


def test_stages_are_sorted_and_totals_add_up() -> None:
    old = NOW - timedelta(hours=3)
    report = build_operation(
        [
            OpenJobs(Stage.EMBEDDING, 2, NOW - timedelta(minutes=5), 1),
            OpenJobs(Stage.QUEUED, 4, old, 0),
        ],
        [],
        QUEUE,
    )
    assert [s.label for s in report.stages] == ["En cola", "Preparando la búsqueda"]
    assert (report.open_jobs, report.stalled, report.oldest) == (6, 1, old)
    assert report.queue_waiting == 4


def test_empty_report() -> None:
    report = build_operation([], [], QueueStatus(None, None))
    assert report.stages == ()
    assert (report.open_jobs, report.stalled, report.oldest, report.unresolved) == (0, 0, None, 0)
    assert report.queue_waiting is None


@pytest.mark.parametrize(
    ("code", "unresolved", "retryable"),
    [
        (ErrorCode.AI_QUOTA, 3, True),
        (ErrorCode.AI_QUOTA, 0, False),
        (ErrorCode.UNREADABLE_PDF, 3, False),
    ],
)
def test_retry_is_offered_only_when_it_can_help(
    code: ErrorCode, unresolved: int, retryable: bool
) -> None:
    report = build_operation([], [Failures(code, 5, unresolved, NOW)], QUEUE)
    [cause] = report.causes
    assert cause.label == CAUSE_LABELS[code]
    assert cause.retryable is retryable
    assert report.unresolved == unresolved
