"""The one-time job for ideas where a value was hidden before BLD-C264 (non-negotiable 4).

Until then "Hide it" masked only the text its detail sits in: a title, a part, "My fix", a receipt or a saved version
made while the value was shown kept it. The desk's "Hide this" reached those, but not the preview of the idea that a
colleague's draft keeps with its similar ideas. This job puts both right, once.

- Queued when the worker starts (`queue_once`, from `service/__main__.py`) until a full run has finished: its audit row
  `hide.rehidden_swept` on `job:hide.rehidden_sweep`. A run limited to some ideas (`payload["ideas"]`, for tests) audits
  on `job:hide.rehidden_sweep:ideas` and does not count.
- The ideas are those with a `hide.rehidden` or `hide.desk_hidden` audit row. It goes by idea, not by the detail the row
  names: that detail is gone when its message was edited since.
- On each, under hide's locks and in a transaction of its own, every value hidden there now is swept as "Hide it" does
  today (`desk._sweep`, `again`). A value its sharer still shows somewhere on the idea is left as they chose, and
  counted.
- No model call, whatever `ai.all` says. It logs and audits counts only, and a second run changes nothing.
"""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from core.db import Conn
from core.logging import get_logger
from hide import desk
from hide.core import is_uuid

log = get_logger("hide")

JOB = "hide.rehidden_sweep"
DONE = "hide.rehidden_swept"  # the audit row that says it has finished
ACTOR = "system:hide"
ENTITY = f"job:{JOB}"  # a full run's audit row; a run limited to some ideas audits on SOME
SOME = f"{ENTITY}:ideas"


def queue_once(conn: Conn) -> int | None:
    """Queue the job unless a full run has finished before, or it is queued or running already (the jobs' dedupe
    index). Returns the job's id, or None when nothing was queued."""
    if conn.execute(
        "SELECT 1 FROM audit_log WHERE action = %s AND entity = %s LIMIT 1", (DONE, ENTITY)
    ).fetchone():
        return None
    from jobs.runner import enqueue

    return enqueue(conn, JOB, {}, dedupe_key=JOB)


def run(conn: Conn, payload: dict[str, Any]) -> dict[str, int]:
    """Every idea where something was hidden again or by the desk; `payload["ideas"]`, when given, limits it to those
    (the worker queues `{}`: all of them). Returns the counts it audits."""
    only = [str(i) for i in payload.get("ideas") or [] if is_uuid(str(i))]
    rows = conn.execute(
        "SELECT DISTINCT i.id FROM audit_log a JOIN ideas i ON a.entity = 'idea:' || i.id::text "
        "WHERE a.action IN ('hide.rehidden', 'hide.desk_hidden') "
        "AND (cardinality(%s::uuid[]) = 0 OR i.id = ANY(%s::uuid[])) ORDER BY i.id",
        (only, only),
    ).fetchall()
    counts = {"ideas": 0, "values": 0, "copies": 0, "still_shown": 0}
    for r in rows:
        done = _one(conn, str(r["id"]))
        if done is None:
            continue
        counts["ideas"] += 1
        for key, n in zip(("values", "copies", "still_shown"), done, strict=True):
            counts[key] += n
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, after) VALUES (%s, %s, %s, %s)",
        (ACTOR, DONE, SOME if only else ENTITY, Jsonb(counts)),
    )
    log.info(
        "hide.rehidden_swept", idea_count=counts["ideas"], hidden_count=counts["values"],
        other_copies=counts["copies"], still_shown_count=counts["still_shown"],
    )  # fmt: skip
    return counts


def _one(conn: Conn, idea_uuid: str) -> tuple[int, int, int] | None:
    """One idea: (values swept, copies changed, values its sharer still shows). None when it is gone."""
    with conn.transaction():
        desk.lock_copies(conn, idea_uuid)
        if conn.execute("SELECT 1 FROM ideas WHERE id = %s", (idea_uuid,)).fetchone() is None:
            return None
        now = desk.hidden_now(conn, idea_uuid)
        copies = sum(
            desk._sweep(conn, idea_uuid, v.value, v.kind, found_by=v.found_by, again=True).copies
            for v in now.values
        )
        return len(now.values), copies, now.still_shown
