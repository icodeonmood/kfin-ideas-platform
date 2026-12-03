"""BLD-A259: a job that fails on a plain Python lookup is a failed job, never a stopped worker.

`jobs.last_error` takes a code only (its CHECK). The runner wrote the text of every `LookupError` there, and `KeyError`
and `IndexError` are LookupErrors whose text is not a code: the write was refused, the error left `run_one`, and the
role guard stopped the whole worker. The job stayed `running`, was put back after ten minutes and did it again, with no
end to its tries. Only a LookupError raised with a code of our own keeps its text now; any other error is its type name,
as it always was for the rest. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import io
import json
import re
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from core import logging as klog
from core.db import Conn
from jobs import runner

TYPE = "test.lookup"
WORDS = (
    "Folio of Kavya Menon"  # what a KeyError's text can carry: never in the row or the log (non-negotiable 3)
)


class _Missing(LookupError):
    """A LookupError of our own, as `similar.IdeaNotFound`: its type name is the code."""


def _key(conn: Conn, payload: dict[str, Any]) -> None:
    _ = {"a": 1}[WORDS]


def _index(conn: Conn, payload: dict[str, Any]) -> None:
    _ = [1][len(payload) + 1]


def _text(conn: Conn, payload: dict[str, Any]) -> None:
    raise LookupError("unknown encoding: " + WORDS)


def _subclass(conn: Conn, payload: dict[str, Any]) -> None:
    raise _Missing("IDEA-2026-000142")


def _code(conn: Conn, payload: dict[str, Any]) -> None:
    raise LookupError("ember_issue_missing")


def _value(conn: Conn, payload: dict[str, Any]) -> None:
    raise ValueError(WORDS)


CASES = [
    pytest.param(_key, "KeyError", id="key"),
    pytest.param(_index, "IndexError", id="index"),
    pytest.param(_text, "LookupError", id="a-lookup-error-with-text"),
    pytest.param(_subclass, "_Missing", id="a-lookup-error-of-our-own"),
    pytest.param(_code, "ember_issue_missing", id="a-code-of-our-own"),
    pytest.param(_value, "ValueError", id="any-other-error"),
]


@pytest.mark.parametrize(("fn", "code"), CASES)
def test_bld_a259_an_error_becomes_a_code_the_column_takes(fn: runner.Handler, code: str) -> None:
    with pytest.raises(Exception) as caught:
        fn(None, {})  # type: ignore[arg-type]
    assert runner._error_code(caught.value) == code
    assert re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", code)  # the CHECK in 20261108000500_platform.sql


@pytest.fixture
def lines() -> Iterator[Callable[[], list[dict[str, Any]]]]:
    stream = io.StringIO()
    klog.configure("INFO", stream)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    klog.configure("INFO")


@pytest.fixture
def queued(db: Conn, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., int]]:
    """Queues one job of a type only this test knows, first in the queue, run by the handler given."""
    ids: list[int] = []

    def make(fn: runner.Handler, *, last_try: bool = False) -> int:
        monkeypatch.setitem(runner.HANDLERS, TYPE, fn)
        job = runner.enqueue(db, TYPE, {})
        assert job is not None
        ids.append(job)
        db.execute(
            "UPDATE jobs SET run_at = '2000-01-01', attempts = CASE WHEN %s THEN max_attempts - 1 ELSE 0 END "
            "WHERE id = %s",
            (last_try, job),
        )
        return job

    yield make
    db.execute("DELETE FROM jobs WHERE id = ANY(%s)", (ids,))


def _row(db: Conn, job: int) -> tuple[str, int, str | None, str | None]:
    row = db.execute(
        "SELECT state, attempts, last_error, locked_by FROM jobs WHERE id = %s", (job,)
    ).fetchone()
    assert row is not None
    return row["state"], row["attempts"], row["last_error"], row["locked_by"]


@pytest.mark.parametrize(("fn", "code"), CASES)
def test_bld_a259_the_job_fails_with_a_code_and_the_runner_goes_on(
    db: Conn,
    queued: Callable[..., int],
    lines: Callable[[], list[dict[str, Any]]],
    fn: runner.Handler,
    code: str,
) -> None:
    job = queued(fn)

    # Before the fix the refused write was raised from here, and so ended the job thread and the worker.
    assert runner.run_one(db, "test-a259")

    assert _row(db, job) == ("queued", 1, code, None)  # one try used, tried again later
    failed = [x for x in lines() if x["event"] == "jobs.failed"]
    assert [(x["job_id"], x["error_code"], x["dead"]) for x in failed] == [(job, code, False)]
    assert "Kavya" not in json.dumps(lines(), ensure_ascii=False)


@pytest.mark.parametrize(("fn", "code"), CASES[:2])
def test_bld_a259_its_last_try_makes_it_dead_and_runs_its_dead_handler(
    db: Conn,
    queued: Callable[..., int],
    monkeypatch: pytest.MonkeyPatch,
    fn: runner.Handler,
    code: str,
) -> None:
    told: list[dict[str, Any]] = []
    monkeypatch.setitem(runner.DEAD_HANDLERS, TYPE, lambda conn, payload: told.append(payload))
    job = queued(fn, last_try=True)

    assert runner.run_one(db, "test-a259")

    assert _row(db, job) == ("dead", 5, code, None)
    assert told == [{}]


@pytest.mark.parametrize(("fn", "code"), CASES[:2])
def test_bld_a259_the_next_job_still_runs(
    db: Conn, queued: Callable[..., int], fn: runner.Handler, code: str
) -> None:
    ran: list[str] = []

    def both(conn: Conn, payload: dict[str, Any]) -> None:
        ran.append("first" if not ran else "next")
        if len(ran) == 1:
            fn(conn, payload)

    first, after = queued(both), queued(both)

    assert runner.run_one(db, "test-a259")
    assert runner.run_one(db, "test-a259")

    assert ran == ["first", "next"]
    assert _row(db, first) == ("queued", 1, code, None)
    assert _row(db, after) == ("done", 1, None, None)
