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
- A draft's stored list of similar ideas also held the person's own team-up note, unmasked, and the review desk's
  comparison. The job takes both out of every stored list, as a draft keeps it today (`similar.views.as_kept`).
- An idea or a list that fails is logged with its idea's id, counted, and does not hold up the others. The audit row is
  written only when nothing failed; otherwise the job fails, the runner tries again, and the next start queues it.
- No model call, whatever `ai.all` says. It logs and audits counts only, and a second run changes nothing.
"""

from __future__ import annotations

from collections.abc import Callable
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
    (the worker queues `{}`: all of them), and every stored list. Returns the counts it audits. Raises a LookupError
    when an idea or a list failed, after all the others are done."""
    only = [str(i) for i in payload.get("ideas") or [] if is_uuid(str(i))]
    rows = conn.execute(
        "SELECT DISTINCT i.id FROM audit_log a JOIN ideas i ON a.entity = 'idea:' || i.id::text "
        "WHERE a.action IN ('hide.rehidden', 'hide.desk_hidden') "
        "AND (cardinality(%s::uuid[]) = 0 OR i.id = ANY(%s::uuid[])) ORDER BY i.id",
        (only, only),
    ).fetchall()
    counts = {"ideas": 0, "values": 0, "copies": 0, "still_shown": 0, "lists": 0, "failed": 0}
    for r in rows:
        done = _tried(conn, str(r["id"]), _one, counts)
        if done is None:
            continue
        counts["ideas"] += 1
        for key, n in zip(("values", "copies", "still_shown"), done, strict=True):
            counts[key] += n
    for idea_uuid in _lists(conn, only):
        counts["lists"] += _tried(conn, idea_uuid, _clean_list, counts) or 0
    log.info(
        "hide.rehidden_swept", idea_count=counts["ideas"], hidden_count=counts["values"],
        other_copies=counts["copies"], still_shown_count=counts["still_shown"], list_count=counts["lists"],
        failed_count=counts["failed"],
    )  # fmt: skip
    if counts["failed"]:
        raise LookupError("rehidden_sweep_incomplete")
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, after) VALUES (%s, %s, %s, %s)",
        (ACTOR, DONE, SOME if only else ENTITY, Jsonb(counts)),
    )
    return counts


def _tried[T](conn: Conn, idea_uuid: str, work: Callable[[Conn, str], T], counts: dict[str, int]) -> T | None:
    """One idea's work, in its own transaction. None when it failed: rolled back, logged and counted."""
    try:
        return work(conn, idea_uuid)
    except Exception as exc:
        if conn.closed:
            raise  # nothing after it could run either
        counts["failed"] += 1
        log.error("hide.rehidden_sweep_failed", idea_id=idea_uuid, error_type=type(exc).__name__)
        return None


def _lists(conn: Conn, only: list[str]) -> list[str]:
    """The ideas whose stored list of similar ideas has something a draft must not keep."""
    rows = conn.execute(
        "SELECT p.idea_uuid FROM idea_parts p WHERE p.key = 'similar' AND EXISTS (SELECT 1 FROM jsonb_array_elements("
        "CASE WHEN jsonb_typeof(p.value) = 'array' THEN p.value ELSE '[]'::jsonb END) m WHERE m ? 'my_request' "
        "OR m->'idea' ?| ARRAY['compare', 'compare_with']) "
        "AND (cardinality(%s::uuid[]) = 0 OR p.idea_uuid = ANY(%s::uuid[])) ORDER BY p.idea_uuid",
        (only, only),
    ).fetchall()
    return [str(r["idea_uuid"]) for r in rows]


def _clean_list(conn: Conn, idea_uuid: str) -> int:
    """One stored list without those. Only its own row is locked: nothing is masked here."""
    from similar.views import as_kept

    with conn.transaction():
        row = conn.execute(
            "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'similar' FOR UPDATE", (idea_uuid,)
        ).fetchone()
        old = row["value"] if row and isinstance(row["value"], list) else []
        new = [as_kept(m) for m in old]
        if new == old:
            return 0
        conn.execute(
            "UPDATE idea_parts SET value = %s WHERE idea_uuid = %s AND key = 'similar'",
            (Jsonb(new), idea_uuid),
        )
        return 1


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
