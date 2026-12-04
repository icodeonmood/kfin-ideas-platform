"""BLD-A266: a job that keeps taking the worker down with it is given up after its five tries, and an orderly stop uses none.

A job's tries were counted only when it failed. One that stops the whole worker, say a file that uses up the memory, never
gets that far: the row stayed `running`, went back in the queue after ten minutes and did it again, without end. Now a job
whose tries are used is marked dead at the claim, and a restart, an upgrade or a crash of another part gives the try back, so
only a job the worker went down with uses one. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import asyncio
import importlib
import io
import json
import re
import threading
from collections.abc import Callable, Iterator
from typing import Any

import psycopg
import pytest
import uvicorn

from core import logging as klog
from core.db import Conn
from jobs import runner
from tests.helpers import ROOT

svc = importlib.import_module("service.__main__")  # imports the module without starting it (BLD-C253)

TYPE = "test.stops"
WORKER = "test-a266"


class _Down(BaseException):
    """The worker went down here: nothing after this line of it runs, as after a kill."""


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """A worker that isn't stopping, and the next test's too."""
    monkeypatch.setattr(runner, "_stopping", threading.Event())
    monkeypatch.setattr(runner, "_running", None)


@pytest.fixture
def lines() -> Iterator[Callable[[], list[dict[str, Any]]]]:
    stream = io.StringIO()
    klog.configure("INFO", stream)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    klog.configure("INFO")


@pytest.fixture
def queued(db: Conn, test_database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., int]]:
    """Queues one job of a type only this test knows, first in the queue, run by the handler given."""
    from core import db as core_db
    from tests import helpers

    real = core_db.connect
    # The give-back opens its own connection: to this test's database, as the worker opens it to its own.
    monkeypatch.setattr(runner, "connect", lambda **kw: real(helpers.db_url(test_database), **kw))
    ids: list[int] = []

    def make(fn: runner.Handler, *, tries: int = 0) -> int:
        monkeypatch.setitem(runner.HANDLERS, TYPE, fn)
        job = runner.enqueue(db, TYPE, {"n": len(ids)})
        assert job is not None
        ids.append(job)
        db.execute("UPDATE jobs SET run_at = '2000-01-01', attempts = %s WHERE id = %s", (tries, job))
        return job

    yield make
    db.execute("DELETE FROM jobs WHERE id = ANY(%s)", (ids,))


def _row(db: Conn, job: int) -> tuple[str, int, str | None, str | None]:
    row = db.execute(
        "SELECT state, attempts, last_error, locked_by FROM jobs WHERE id = %s", (job,)
    ).fetchone()
    assert row is not None
    return row["state"], row["attempts"], row["last_error"], row["locked_by"]


def _ten_minutes_later(db: Conn, job: int) -> None:
    """The worker is back, and the job it left `running` goes back in the queue."""
    db.execute("UPDATE jobs SET locked_at = now() - interval '11 minutes' WHERE id = %s", (job,))
    runner.reap_stale(db)
    db.execute("UPDATE jobs SET run_at = '2000-01-01' WHERE id = %s", (job,))
    runner._stopping.clear()


# ---- a job that takes the worker down ---------------------------------------------------------------------------


def test_bld_a266_a_job_the_worker_went_down_with_five_times_is_not_run_again(
    db: Conn,
    queued: Callable[..., int],
    lines: Callable[[], list[dict[str, Any]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told: list[dict[str, Any]] = []
    monkeypatch.setitem(runner.DEAD_HANDLERS, TYPE, lambda conn, payload: told.append(payload))
    runs: list[int] = []

    def down(conn: Conn, payload: dict[str, Any]) -> None:
        runs.append(1)
        raise _Down

    job = queued(down)
    for n in range(1, 6):
        with pytest.raises(_Down):
            runner.run_one(db, WORKER)
        assert _row(db, job) == ("running", n, None, WORKER)
        _ten_minutes_later(db, job)

    assert runner.run_one(db, WORKER)  # the sixth claim: before, it ran and took the worker down again

    assert len(runs) == 5
    assert _row(db, job) == ("dead", 5, "worker_stopped", None)
    assert told == [{"n": 0}]  # people are told, as for any job given up
    failed = [x for x in lines() if x["event"] == "jobs.failed"]
    assert [(x["job_id"], x["job_type"], x["error_code"], x["dead"]) for x in failed] == [
        (job, TYPE, "worker_stopped", True)
    ]


def test_bld_a266_with_a_try_left_it_runs_and_can_finish(db: Conn, queued: Callable[..., int]) -> None:
    ran: list[int] = []
    job = queued(lambda conn, payload: ran.append(1), tries=4)
    assert runner.run_one(db, WORKER)
    assert ran == [1]
    assert _row(db, job) == ("done", 5, None, None)


def test_bld_a266_the_next_job_runs_though_the_dead_handler_fails(
    db: Conn, queued: Callable[..., int], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(conn: Conn, payload: dict[str, Any]) -> None:
        raise ValueError("no")

    monkeypatch.setitem(runner.DEAD_HANDLERS, TYPE, fails)
    ran: list[int] = []
    used, after = (
        queued(lambda conn, payload: ran.append(payload["n"]), tries=5),
        queued(lambda conn, payload: ran.append(payload["n"])),
    )
    assert runner.run_one(db, WORKER)
    assert runner.run_one(db, WORKER)
    assert _row(db, used) == ("dead", 5, "worker_stopped", None)
    assert ran == [1]
    assert _row(db, after)[0] == "done"


# ---- an orderly stop ---------------------------------------------------------------------------------------------


def test_bld_a266_six_restarts_use_none_of_its_tries(db: Conn, queued: Callable[..., int]) -> None:
    stops = [6]

    def stopped(conn: Conn, payload: dict[str, Any]) -> None:
        if stops[0]:
            stops[0] -= 1
            runner.give_back()  # the worker is asked to stop while this job runs, and ends before it does
            raise _Down

    job = queued(stopped)
    for _ in range(6):
        with pytest.raises(_Down):
            runner.run_one(db, WORKER)
        assert _row(db, job) == ("running", 0, None, WORKER)  # not back at once: it can't run twice
        _ten_minutes_later(db, job)

    assert runner.run_one(db, WORKER)
    assert _row(db, job) == ("done", 1, None, None)


def test_bld_a266_after_a_stop_no_job_is_claimed(db: Conn, queued: Callable[..., int]) -> None:
    job = queued(lambda conn, payload: None)
    runner.give_back()
    assert runner.run_one(db, WORKER) is False
    assert _row(db, job) == ("queued", 0, None, None)


def test_bld_a266_a_job_that_hangs_keeps_its_try_used(
    db: Conn, queued: Callable[..., int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """IT restarts the worker because of it: it had run for ten minutes or more (lane E)."""

    def hangs(conn: Conn, payload: dict[str, Any]) -> None:
        run = runner._running
        assert run is not None
        monkeypatch.setattr(runner, "_running", run._replace(since=run.since - 600))
        runner.give_back()
        raise _Down

    job = queued(hangs)
    with pytest.raises(_Down):
        runner.run_one(db, WORKER)
    assert _row(db, job) == ("running", 1, None, WORKER)


@pytest.mark.parametrize(
    ("state", "by"), [("done", None), ("queued", None), ("dead", None), ("running", "another-worker")]
)
def test_bld_a266_a_row_that_moved_on_is_not_touched(
    db: Conn, queued: Callable[..., int], state: str, by: str | None
) -> None:
    """The job ended, went back to waiting, or is another worker's, at the same moment as the stop (lanes C and E)."""

    def moves(conn: Conn, payload: dict[str, Any]) -> None:
        db.execute("UPDATE jobs SET state = %s, locked_by = %s WHERE id = %s", (state, by, job))
        runner.give_back()
        raise _Down

    job = queued(moves, tries=2)
    with pytest.raises(_Down):
        runner.run_one(db, WORKER)
    assert _row(db, job) == (state, 3, None, by)


def test_bld_a266_a_job_that_waits_or_fails_after_the_stop_has_the_right_tries(
    db: Conn, queued: Callable[..., int]
) -> None:
    def waits(conn: Conn, payload: dict[str, Any]) -> None:
        runner.give_back()
        raise runner.JobWaits(30, "waiting_turn")

    job = queued(waits, tries=3)
    assert runner.run_one(db, WORKER)
    assert _row(db, job) == ("queued", 3, "waiting_turn", None)

    runner._stopping.clear()

    def fails(conn: Conn, payload: dict[str, Any]) -> None:
        runner.give_back()
        raise ValueError("no")

    job = queued(fails, tries=3)
    assert runner.run_one(db, WORKER)
    assert _row(db, job) == ("queued", 4, "ValueError", None)


def test_bld_a266_the_last_try_still_makes_it_dead_after_a_stop(db: Conn, queued: Callable[..., int]) -> None:
    def fails(conn: Conn, payload: dict[str, Any]) -> None:
        runner.give_back()
        raise ValueError("no")

    job = queued(fails, tries=4)
    assert runner.run_one(db, WORKER)
    assert _row(db, job) == ("dead", 5, "ValueError", None)


def test_bld_a266_its_read_for_it_counts_the_jobs_given_up(db: Conn, queued: Callable[..., int]) -> None:
    """The line in docs/UAT.md, word for word."""
    reads = re.findall(
        r'psql -U ideas -d ideas -c "(SELECT type, last_error, count[^"]+)"',
        (ROOT / "docs/UAT.md").read_text(),
    )
    assert len(reads) == 1
    queued(lambda conn, payload: None, tries=5)
    queued(lambda conn, payload: None, tries=5)
    queued(lambda conn, payload: None)
    for _ in range(3):
        assert runner.run_one(db, WORKER)
    rows = [tuple(r.values()) for r in db.execute(reads[0]) if r["type"] == TYPE]
    assert rows == [(TYPE, "worker_stopped", 2)]


# ---- who calls it (no database) ----------------------------------------------------------------------------------


def test_bld_a266_the_server_gives_the_try_back_before_it_waits_for_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    did: list[str] = []

    async def stop(self: uvicorn.Server, sockets: Any = None) -> None:
        did.append("the server stops")

    monkeypatch.setattr(uvicorn.Server, "shutdown", stop)
    monkeypatch.setattr(runner, "give_back", lambda: did.append("the try is given back"))
    asyncio.run(svc.Server(uvicorn.Config("api.app:app", log_config=None)).shutdown())
    assert did == ["the try is given back", "the server stops"]


def _crash(monkeypatch: pytest.MonkeyPatch, role: str, give_back: Callable[[], None]) -> list[str]:
    did: list[str] = []

    def back() -> None:
        did.append("given back")
        give_back()

    def target() -> None:
        raise RuntimeError("no")

    monkeypatch.setattr(runner, "give_back", back)
    monkeypatch.setattr(svc.os, "_exit", lambda code: did.append(f"exit {code}"))
    svc._guard(role, target).join(10)
    return did


def test_bld_a266_a_crash_of_another_part_gives_the_jobs_try_back(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _crash(monkeypatch, "ticker", lambda: None) == ["given back", "exit 1"]


def test_bld_a266_a_crash_of_the_job_runner_gives_nothing_back(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _crash(monkeypatch, "jobs", lambda: None) == ["exit 1"]


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_bld_a266_the_worker_ends_whatever_the_give_back_does(monkeypatch: pytest.MonkeyPatch) -> None:
    def down() -> None:
        raise _Down

    assert _crash(monkeypatch, "ticker", down) == ["given back", "exit 1"]


@pytest.fixture
def running(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "_running", runner._Running(7, WORKER, 0, runner.time.monotonic()))


def test_bld_a266_with_the_database_gone_it_says_so_and_goes_on(
    monkeypatch: pytest.MonkeyPatch, lines: Callable[[], list[dict[str, Any]]], running: None
) -> None:
    def gone(**kw: Any) -> Conn:
        raise psycopg.OperationalError("connection refused: host db.synthetic.local")

    monkeypatch.setattr(runner, "connect", gone)
    runner.give_back()
    assert runner._stopping.is_set()
    said = [x for x in lines() if x["event"] == "jobs.give_back_failed"]
    assert [(x["job_id"], x["error_type"]) for x in said] == [(7, "OperationalError")]
    assert "synthetic.local" not in json.dumps(lines())


def test_bld_a266_a_database_that_does_not_answer_holds_up_the_stop_for_seconds_only(
    monkeypatch: pytest.MonkeyPatch, running: None
) -> None:
    """Docker gives a worker ten seconds to stop, and the requests it is answering need some of them."""
    assert runner.GIVE_BACK_S <= 3
    answers = threading.Event()

    def silent(**kw: Any) -> Conn:
        answers.wait(30)
        raise psycopg.OperationalError

    monkeypatch.setattr(runner, "connect", silent)
    monkeypatch.setattr(runner, "GIVE_BACK_S", 0.1)
    began = runner.time.monotonic()
    runner.give_back()
    took = runner.time.monotonic() - began
    answers.set()
    assert took < 5
