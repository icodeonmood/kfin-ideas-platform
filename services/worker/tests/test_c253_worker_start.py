"""BLD-C253: the worker's start wiring for the names backfill (BLD-C252, DEC-142), `service/__main__.py`.

With the jobs role, the files' start sweep (BLD-C227) and then the names backfill run once each, before the name model
warms up and before the job runner starts. Without the jobs role neither runs. `_names_backfill` only queues the job
(`hide.backfill.queue_once`) on its own autocommit connection. It logs by event name only, and a database that is
not up never stops the worker: the next start queues it. No database and no threads: each step is stood in for.
`python -m service` still starts the worker, because `main()` runs under `__name__ == "__main__"`."""

from __future__ import annotations

import importlib
import sys
import types
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

svc = importlib.import_module("service.__main__")


class _Log:
    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def __getattr__(self, level: str) -> Any:
        return lambda event, **fields: self.lines.append((level, event, fields))


def _start(monkeypatch: pytest.MonkeyPatch, roles: set[str]) -> list[str]:
    """Run `main()` with each start step and role stood in for; returns the steps in the order they ran."""
    steps: list[str] = []
    monkeypatch.setattr(svc, "get_settings", lambda: SimpleNamespace(roles=roles))
    monkeypatch.setattr(svc, "log", _Log())
    monkeypatch.setattr(svc, "ensure_buckets", lambda: steps.append("buckets"))
    monkeypatch.setattr(svc, "_speech_route_guard", lambda: steps.append("speech_guard"))
    monkeypatch.setattr(svc, "_file_start_sweep", lambda: steps.append("file_sweep"))
    monkeypatch.setattr(svc, "_names_backfill", lambda: steps.append("names_backfill"))
    monkeypatch.setattr(svc, "_rehidden_sweep", lambda: steps.append("rehidden_sweep"))
    monkeypatch.setattr(svc, "_guard", lambda name, _target: steps.append(f"role:{name}"))
    monkeypatch.setattr(svc, "_serve_api", lambda _settings: steps.append("api"))
    detect = types.ModuleType("pii.detect")  # the name model is never loaded here
    detect.warm_up = lambda: steps.append("name_model")
    monkeypatch.setitem(sys.modules, "pii.detect", detect)
    svc.main()
    return steps


def test_bld_c253_with_the_jobs_role_the_backfill_is_queued_once_after_the_sweep_before_the_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _start(monkeypatch, {"api", "jobs"}) == [
        "buckets",
        "speech_guard",
        "file_sweep",
        "names_backfill",
        "rehidden_sweep",
        "name_model",
        "role:jobs",
        "api",
    ]


def test_bld_c253_without_the_jobs_role_neither_the_sweep_nor_the_backfill_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _start(monkeypatch, {"api", "scheduler"}) == ["buckets", "speech_guard", "role:scheduler", "api"]


def _backfill(
    monkeypatch: pytest.MonkeyPatch, queue_once: Any, connect: Any = None
) -> tuple[_Log, list[Any]]:
    """Run `_names_backfill` with the database and the queue stood in for; returns its log and each connect call's
    keyword arguments."""
    opened: list[Any] = []
    conn = object()

    @contextmanager
    def fake_connect(*_args: Any, **kwargs: Any) -> Any:
        opened.append(kwargs)
        yield conn

    log = _Log()
    monkeypatch.setattr(svc, "log", log)
    monkeypatch.setattr("core.db.connect", connect or fake_connect)
    monkeypatch.setattr("hide.backfill.queue_once", lambda c: queue_once(c, conn))
    svc._names_backfill()
    return log, opened


def test_bld_c253_names_backfill_queues_on_its_own_autocommit_connection_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def queue_once(c: Any, conn: Any) -> int:
        assert c is conn
        return 41

    log, opened = _backfill(monkeypatch, queue_once)
    assert opened == [{"autocommit": True}]
    assert log.lines == [("info", "service.names_backfill_queued", {})]


def test_bld_c253_names_backfill_says_nothing_when_it_finished_before_or_is_queued_already(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    log, opened = _backfill(monkeypatch, lambda _c, _conn: None)
    assert opened == [{"autocommit": True}] and log.lines == []


@pytest.mark.parametrize("where", ["connect", "queue_once"])
def test_bld_c253_names_backfill_never_stops_the_worker_when_the_database_is_not_up(
    monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    def down(*_args: Any, **_kwargs: Any) -> Any:
        raise psycopg.OperationalError("connection refused")

    if where == "connect":
        log, _ = _backfill(monkeypatch, lambda _c, _conn: 1, connect=down)
    else:
        log, _ = _backfill(monkeypatch, down)
    # The error's type only, never its text (non-negotiable 3).
    assert log.lines == [("error", "service.names_backfill_skipped", {"error_type": "OperationalError"})]


def test_bld_c253_python_m_service_still_starts_the_worker() -> None:
    """The image runs `python -m service` (services/worker/Dockerfile), where `__name__` is "__main__"."""
    root = Path(__file__).resolve().parents[1]
    assert 'CMD ["python", "-m", "service"]' in (root / "Dockerfile").read_text(encoding="utf-8")
    lines = [
        ln for ln in (root / "service" / "__main__.py").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]
    assert lines[-2].startswith('if __name__ == "__main__":') and lines[-1] == "    main()"
    assert "main()" not in [
        ln.strip() for ln in lines[:-1] if not ln.startswith((" ", "\t"))
    ]  # never on import
