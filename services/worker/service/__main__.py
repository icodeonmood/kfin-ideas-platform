"""Worker entry point: `python -m service`. Runs the roles listed in WORKER_ROLES as threads.

If any role stops unexpectedly the whole process exits, so the container restarts in a clean state. The job that was
running then gets its try back, unless it was the job runner that stopped; on a stop or a restart too (BLD-A266).
"""

from __future__ import annotations

import asyncio
import os
import socket
import threading
import time
from typing import Any

import uvicorn

from attachments.store import ensure_buckets
from core.config import get_settings
from core.logging import get_logger
from index.indexer import Indexer
from jobs import handlers as _handlers  # noqa: F401 - registers job handlers
from jobs import runner as jobs
from jobs import schedule
from repo_writer.writer import RepoWriter

log = get_logger("service")


def _guard(name: str, target: object) -> threading.Thread:
    def run() -> None:
        try:
            target()  # type: ignore[operator]
        except Exception:
            log.exception("service.role_crashed", role=name)
        finally:
            try:
                if name != "jobs":
                    jobs.give_back()
            finally:
                os._exit(1)

    t = threading.Thread(target=run, name=name, daemon=True)
    t.start()
    return t


def ticker(poll_seconds: float = 20.0) -> None:
    """Send email that has come due and, every minute, check time limits (reminders, breaches, escalations,
    §3.6), the automatic switch-offs for the scanner and email bounces (§7.6) and the file checks waiting for the
    gatekeeper (BLD-C226). The watch runs once 60 s have passed, on the 20-second poll: 60 to 80 s apart."""
    from comms.send import send_due
    from core.db import connect
    from core.watch import Watch
    from sla.engine import tick

    last_sla = 0.0
    watch = Watch()
    with connect(autocommit=True) as conn:
        while True:
            send_due(conn)
            if time.monotonic() - last_sla >= 60:
                tick(conn)
                watch.run(conn)  # scanner and bounce switch-offs (§7.6)
                last_sla = time.monotonic()
            time.sleep(poll_seconds)


class Server(uvicorn.Server):
    """On a stop signal (`docker stop`, a restart, an upgrade) the job that is running gets its try back first, and then
    the server waits for the requests it is answering. A worker killed for its memory gets no signal (BLD-A266)."""

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        await asyncio.to_thread(jobs.give_back)
        await super().shutdown(sockets)


def _serve_api(settings: Any) -> None:
    """The API on the default network and 127.0.0.1 only, never the speech network (BLD-C017)."""
    from core.netbind import BindError, api_hosts

    try:
        hosts = api_hosts(settings.worker_api_bind_peer)
    except BindError as exc:
        log.error("service.api_bind_refused", error_code=exc.code)
        raise SystemExit(3) from None
    sockets = []
    for host in hosts:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, settings.worker_port))
        sock.listen(2048)
        sock.set_inheritable(True)
        sockets.append(sock)
    log.info("service.api_listening", socket_count=len(sockets), everywhere=len(hosts) == 1)
    config = uvicorn.Config(
        "api.app:app",
        port=settings.worker_port,
        access_log=False,  # request lines can carry IDs in paths; we log our own events
        log_config=None,
    )
    Server(config).run(sockets=sockets)


def _speech_route_guard() -> None:
    """DEC-096 (BLD-C007): voice notes never run on the fake speech route outside dev and test. The watch checks
    every minute; this checks once before anything else starts, and switches `capture.voice` off (audited)."""
    from core.db import connect
    from core.watch import Watch

    try:
        with connect(autocommit=True) as conn:
            if Watch.speech_route(conn):
                log.error("service.voice_switched_off_fake_speech")
    except Exception as exc:  # the database not up yet: the watch's first minute catches it
        log.warning("service.speech_guard_skipped", error_type=type(exc).__name__)


def _file_start_sweep() -> None:
    """BLD-C227: once per worker start, before any job is taken, files an earlier build (r3) let die of its waits go
    back to waiting for the gatekeeper (`attachments.files.start_sweep`: it logs and audits its own count, and a
    failure part-way). Nothing is checked or opened by it."""
    from attachments.files import start_sweep
    from core.db import connect

    try:
        with connect(autocommit=True) as conn:
            start_sweep(conn)
    except Exception as exc:  # the database not up: the sweep could not start, and the worker still runs
        log.error("service.file_start_sweep_skipped", error_type=type(exc).__name__)


def _names_backfill() -> None:
    """BLD-C252 (DEC-142): once per worker start, queue the one-off names backfill unless it has finished before
    (`hide.backfill.queue_once`). Only queued here: the job runner runs it, with no model call."""
    from core.db import connect
    from hide.backfill import queue_once

    try:
        with connect(autocommit=True) as conn:
            if queue_once(conn) is not None:
                log.info("service.names_backfill_queued")
    except Exception as exc:  # the database not up: the next start queues it
        log.error("service.names_backfill_skipped", error_type=type(exc).__name__)


def _rehidden_sweep() -> None:
    """BLD-C264: once per worker start, queue the one-time job for copies "Hide it" left before, unless it has finished
    (`hide.rehidden.queue_once`). Only queued here: the job runner runs it, with no model call."""
    from core.db import connect
    from hide.rehidden import queue_once

    try:
        with connect(autocommit=True) as conn:
            if queue_once(conn) is not None:
                log.info("service.rehidden_sweep_queued")
    except Exception as exc:  # the database not up: the next start queues it
        log.error("service.rehidden_sweep_skipped", error_type=type(exc).__name__)


def main() -> None:
    settings = get_settings()
    roles = settings.roles
    log.info("service.starting", roles=sorted(roles))
    if "api" in roles:
        ensure_buckets()
    _speech_route_guard()
    if "jobs" in roles:
        _file_start_sweep()  # before the name model's warm-up and before the job runner starts
        _names_backfill()
        _rehidden_sweep()
    if "repo_writer" in roles:
        _guard("repo_writer", RepoWriter(settings).run_forever)
    if "indexer" in roles:
        _guard("indexer", Indexer(settings).run_forever)
    if "jobs" in roles:
        # Load the name model before the first scan: a cold load can take longer than the scan's whole budget.
        from pii.detect import warm_up

        started = time.monotonic()
        warm_up()
        log.info("service.ner_ready", duration_ms=int((time.monotonic() - started) * 1000))
        _guard("jobs", jobs.run_forever)
    if "scheduler" in roles:
        _guard("scheduler", schedule.run_forever)
    if "ticker" in roles:
        _guard("ticker", ticker)
    if "api" in roles:
        _serve_api(settings)
    else:
        threading.Event().wait()


# `python -m service`, the worker image's CMD; a test imports the module without starting it (BLD-C253)
if __name__ == "__main__":
    main()
