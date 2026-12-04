"""The one-time job for ideas where a value was hidden before BLD-C264 (non-negotiable 4). Not written yet: its tests come
first (`tests/test_c264_rehidden_job_db.py`)."""

from __future__ import annotations

from typing import Any

from core.db import Conn

JOB = "hide.rehidden_sweep"
DONE = "hide.rehidden_swept"
ENTITY = f"job:{JOB}"
SOME = f"{ENTITY}:ideas"


def queue_once(conn: Conn) -> int | None:
    return None


def run(conn: Conn, payload: dict[str, Any]) -> dict[str, int]:
    return {"ideas": 0, "values": 0, "copies": 0, "still_shown": 0}


def _one(conn: Conn, idea_uuid: str) -> tuple[int, int, int] | None:
    return None
