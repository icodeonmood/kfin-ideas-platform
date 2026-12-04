"""Claim and run jobs. Handlers register by type; failures retry with backoff, then go `dead`.

Payloads hold IDs only, and `last_error` holds an error code (the column enforces it).

A handler that cannot run yet for a reason that is not a failure raises `JobWaits` (BLD-C225): the job goes back to
the queue after `seconds`, with `last_error` set to the wait's `code`, and the claim's try is given back, so a wait
never uses a try, never makes the job `dead` and never runs the dead handler. Today only the file check waits this
way, while the gatekeeper is switched off (`attachments.files`, BLD-C107 amended).

A job that takes the whole worker down never gets as far as failing. Its try counts all the same, and a job whose tries
are used is marked `dead` when it is claimed, not run again (`worker_stopped`). A worker that is stopped in order, or
goes down for another part of it, gives the try back first (`give_back`), so a restart uses none (BLD-A266).
"""

from __future__ import annotations

import re
import socket
import threading
import time
from collections.abc import Callable
from typing import Any, NamedTuple

from psycopg.types.json import Jsonb

from core.db import Conn, connect
from core.logging import get_logger

log = get_logger("jobs")

Handler = Callable[[Conn, dict[str, Any]], None]
HANDLERS: dict[str, Handler] = {}
DEAD_HANDLERS: dict[str, Handler] = {}  # run once when a job of that type goes dead, to tell people
BACKOFF_MINUTES = (1, 5, 15, 60)
_CODE = re.compile(r"[A-Za-z0-9_.:-]{1,120}")  # what the CHECK on `jobs.last_error` takes


class JobWaits(Exception):
    """The job cannot run yet and has not failed (BLD-C225): it runs again after `seconds`, and the try it was
    claimed with is given back. `code` is a reason code (it goes to `last_error` and the log), never text."""

    def __init__(self, seconds: int, code: str) -> None:
        super().__init__(code)
        self.seconds, self.code = int(seconds), code


def handler(job_type: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        HANDLERS[job_type] = fn
        return fn

    return register


def on_dead(job_type: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        DEAD_HANDLERS[job_type] = fn
        return fn

    return register


def enqueue(
    conn: Conn, job_type: str, payload: dict[str, Any], *, dedupe_key: str | None = None
) -> int | None:
    row = conn.execute(
        "INSERT INTO jobs (type, payload, dedupe_key) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING RETURNING id",
        (job_type, Jsonb(payload), dedupe_key),
    ).fetchone()
    return int(row["id"]) if row else None


def _error_code(exc: Exception) -> str:
    """What a failed job records, in `last_error` and in the log: the text of a LookupError raised with a code of our
    own, otherwise the error's type name. A KeyError or an IndexError is a LookupError too, but its text is not a code
    and can carry data (non-negotiable 3): the column refused it, and that stopped the worker (BLD-A259)."""
    text = str(exc) if type(exc) is LookupError else ""
    return text if _CODE.fullmatch(text) else type(exc).__name__[:120]


class _Running(NamedTuple):
    job_id: int
    worker_id: str
    tries: int  # before the claim
    since: float


_running: _Running | None = None  # the job this worker runs now, from before its claim commits
_stopping = threading.Event()  # the worker is going down: no job is claimed
_claiming = threading.Lock()  # held for a whole claim, so a stop comes before it or after it

WORKER_STOPPED = "worker_stopped"  # `last_error` of a job whose tries were used by stops of the worker
HANGS_AFTER_S = 600.0
# Docker gives a worker ten seconds to stop, and the requests it is answering need some of them.
GIVE_BACK_S = 3.0


def give_back() -> None:
    """The worker is going down, and not for the job it runs: no other job is claimed, and that job's tries are set back to
    what they were before its claim. Its row stays `running` until `reap_stale`, so it can't run twice at once. A row that
    has moved on is left alone. A job that has run for ten minutes keeps its try used: the stop may be because of it.
    Never raises, and takes a few seconds at most, whatever the database does (BLD-A266)."""
    held = _claiming.acquire(timeout=1)
    _stopping.set()
    run = _running
    if held:
        _claiming.release()
    if run is None or time.monotonic() - run.since >= HANGS_AFTER_S:
        return

    def put_back() -> None:
        try:
            with connect(autocommit=True) as conn:
                conn.execute(
                    "UPDATE jobs SET attempts = %s WHERE id = %s AND state = 'running' AND locked_by = %s",
                    (run.tries, run.job_id, run.worker_id),
                )
        except Exception as exc:
            log.warning("jobs.give_back_failed", job_id=run.job_id, error_type=type(exc).__name__)

    t = threading.Thread(target=put_back, name="jobs.give_back", daemon=True)
    t.start()
    t.join(GIVE_BACK_S)


def run_one(conn: Conn, worker_id: str) -> bool:
    """Claim the next due job and run it. Returns False when nothing is due, or the worker is going down."""
    global _running
    try:
        with _claiming:
            job = None if _stopping.is_set() else _claim(conn, worker_id)
        if job is None:
            return False
        if job["attempts"] >= job["max_attempts"]:
            _failed(conn, job, WORKER_STOPPED, dead=True)
        else:
            _run(conn, job)
        return True
    finally:
        _running = None


def _claim(conn: Conn, worker_id: str) -> dict[str, Any] | None:
    """The next due job, marked `running`, or `dead` when its tries are used."""
    global _running
    with conn.transaction():
        # Only types this worker can run: a job for a later block waits instead of failing.
        job = conn.execute(
            "SELECT id, type, payload, attempts, max_attempts FROM jobs WHERE state = 'queued' AND run_at <= now() "
            "AND type = ANY(%s) ORDER BY run_at, id LIMIT 1 FOR UPDATE SKIP LOCKED",
            (sorted(HANDLERS),),
        ).fetchone()
        if job is None:
            return None
        if job["attempts"] >= job["max_attempts"]:
            conn.execute(
                "UPDATE jobs SET state = 'dead', last_error = %s, locked_by = NULL WHERE id = %s",
                (WORKER_STOPPED, job["id"]),
            )
            return job
        _running = _Running(job["id"], worker_id, job["attempts"], time.monotonic())
        conn.execute(
            "UPDATE jobs SET state = 'running', locked_by = %s, locked_at = now(), attempts = attempts + 1 WHERE id = %s",
            (worker_id, job["id"]),
        )
    return job


def _run(conn: Conn, job: dict[str, Any]) -> None:
    """Run a claimed job and write how it ended. The tries are written from what they were before the claim, so that they are
    right whatever `give_back` did meanwhile."""
    fn = HANDLERS.get(job["type"])
    try:
        if fn is None:
            raise LookupError("no_handler")
        fn(conn, job["payload"])
    except JobWaits as wait:
        # Not a try: `attempts` is back where it was before the claim (BLD-C225).
        conn.execute(
            "UPDATE jobs SET state = 'queued', attempts = %s, run_at = now() + make_interval(secs => %s), "
            "last_error = %s, locked_by = NULL WHERE id = %s",
            (job["attempts"], wait.seconds, wait.code[:120], job["id"]),
        )
        log.info("jobs.waiting", job_id=job["id"], job_type=job["type"], code=wait.code[:120])
        return
    except Exception as exc:
        attempts = job["attempts"] + 1
        dead = attempts >= job["max_attempts"]
        delay = BACKOFF_MINUTES[min(attempts - 1, len(BACKOFF_MINUTES) - 1)]
        code = _error_code(exc)
        conn.execute(
            "UPDATE jobs SET state = %s, attempts = %s, run_at = now() + make_interval(mins => %s), last_error = %s, "
            "locked_by = NULL WHERE id = %s",
            ("dead" if dead else "queued", attempts, delay, code, job["id"]),
        )
        _failed(conn, job, code, dead=dead)
        return
    conn.execute(
        "UPDATE jobs SET state = 'done', locked_by = NULL, last_error = NULL WHERE id = %s", (job["id"],)
    )


def _failed(conn: Conn, job: dict[str, Any], code: str, *, dead: bool) -> None:
    """The log line of a try that failed and, when the job is given up, its dead handler, once the row says so."""
    log.error("jobs.failed", job_id=job["id"], job_type=job["type"], error_code=code, dead=dead)
    if dead and job["type"] in DEAD_HANDLERS:
        try:
            DEAD_HANDLERS[job["type"]](conn, job["payload"])
        except Exception as exc:
            log.error("jobs.dead_handler_failed", job_id=job["id"], error_type=type(exc).__name__)


STALE_AFTER = "10 minutes"


def reap_stale(conn: Conn) -> int:
    """Jobs left `running` by a worker that died mid-job go back to the queue. Attempts are kept: after the last one the
    job is given up at its next claim (BLD-A266)."""
    n = conn.execute(
        "UPDATE jobs SET state = 'queued', locked_by = NULL WHERE state = 'running' "
        "AND locked_at < now() - %s::interval",
        (STALE_AFTER,),
    ).rowcount
    if n:
        log.warning("jobs.reaped", job_count=n)
    return n


def run_forever(stop: Any = None, poll_seconds: float = 1.0) -> None:
    worker_id = f"{socket.gethostname()}:{id(stop)}"
    log.info("jobs.started", job_types=sorted(HANDLERS))
    with connect(autocommit=True) as conn:
        last_reap = 0.0
        while stop is None or not stop.is_set():
            if time.monotonic() - last_reap > 60:
                reap_stale(conn)
                last_reap = time.monotonic()
            if not run_one(conn, worker_id):
                time.sleep(poll_seconds)
