"""The one-time job for ideas where a value was hidden before BLD-C264 (non-negotiable 4).

Until then "Hide it" masked only the text its detail sits in: a title, a part, "My fix", a receipt or a saved version
made while the value was shown kept it. The desk's "Hide this" reached those, but not the preview of the idea that a
colleague's draft keeps with its similar ideas. This job puts both right, once.

- Queued when the worker starts (`queue_once`, from `service/__main__.py`) until a full run has finished: its audit row
  `hide.rehidden_swept` on `job:hide.rehidden_sweep`. A run limited to some ideas (`payload["ideas"]`, for tests) audits
  on `job:hide.rehidden_sweep:ideas` and does not count.
- The ideas are those with a `hide.rehidden` or `hide.desk_hidden` audit row, and the shared ideas with a hidden detail
  that sit in someone's stored list: the gatekeeper's re-check and the names pass leave no such row, and did not reach
  the lists either.
- An idea's own copies change only for what someone chose to hide: a detail the desk hid, or one a `hide.rehidden` row
  names. Under hide's locks and in a transaction of its own, each such value is swept as "Hide it" does today
  (`desk._sweep`, `again`). What only the rules or the gatekeeper found is left: the rules take some words beside a folio
  for a name, and a title has no "Show it". A value its sharer still shows somewhere on the idea is left as they chose,
  and counted.
- A detail hidden again before BLD-C264 may be gone (its message was edited since), and its value with it. Which words to
  mask is then not known, and nothing is guessed: one audit row `hide.rehidden_skipped` names the detail, and the idea is
  counted.
- Then the previews of the idea in every stored list are masked as a draft stores one today (`HiddenNow.masker`): what
  was chosen, and what was found unless the idea's own lines still show it.
- A draft's stored list of similar ideas also held the person's own team-up note, unmasked, and the review desk's
  comparison. The job takes both out of every stored list, as a draft keeps it today (`similar.views.as_kept`).
- Every idea it changes has one audit row `hide.rehidden_changed`: how many values and copies, and whose lists.
- An idea or a list that fails is logged with its idea's id, counted, and does not hold up the others. The audit row is
  written only when nothing failed; otherwise the job fails, the runner tries again, and the next start queues it.
- No model call, whatever `ai.all` says. It logs and audits counts only, and a second run changes nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any

from psycopg.types.json import Jsonb

from core.db import Conn
from core.logging import get_logger
from hide import desk, keys
from hide.core import audit, is_uuid

log = get_logger("hide")

JOB = "hide.rehidden_sweep"
DONE = "hide.rehidden_swept"  # the audit row that says it has finished
CHANGED = "hide.rehidden_changed"  # one per idea it changed, on `idea:<uuid>`
SKIPPED = "hide.rehidden_skipped"  # one per detail it could not put right, on `idea:<uuid>`
DETAIL_GONE = "detail_gone"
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
    """Every idea where something was hidden again or by the desk, every idea with a hidden detail in a stored list, and
    every stored list; `payload["ideas"]`, when given, limits it to those (the worker queues `{}`: all of them). Returns
    the counts it audits. Raises a LookupError when the stored texts do not open with this server's keys (`keys.check`,
    BLD-F121), before anything is read, and when an idea or a list failed, after all the others are done."""
    only = [str(i) for i in payload.get("ideas") or [] if is_uuid(str(i))]
    keys.check(conn, only)
    rows = conn.execute(
        "SELECT DISTINCT i.id FROM audit_log a JOIN ideas i ON a.entity = 'idea:' || i.id::text "
        "WHERE a.action IN ('hide.rehidden', 'hide.desk_hidden') "
        "AND (cardinality(%s::uuid[]) = 0 OR i.id = ANY(%s::uuid[])) ORDER BY i.id",
        (only, only),
    ).fetchall()
    counts = {"ideas": 0, "values": 0, "copies": 0, "still_shown": 0, "skipped": 0, "lists": 0, "failed": 0}
    for idea_uuid in sorted({*(str(r["id"]) for r in rows), *_previewed(conn, only)}):
        done = _tried(conn, idea_uuid, _one, counts)
        if done is None:
            continue
        counts["ideas"] += 1
        for key, n in done.items():
            counts[key] += n
    for idea_uuid in _lists(conn, only):
        counts["lists"] += _tried(conn, idea_uuid, _clean_list, counts) or 0
    log.info(
        "hide.rehidden_swept", idea_count=counts["ideas"], hidden_count=counts["values"],
        other_copies=counts["copies"], still_shown_count=counts["still_shown"], skipped_count=counts["skipped"],
        list_count=counts["lists"], failed_count=counts["failed"],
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


def _previewed(conn: Conn, only: list[str]) -> list[str]:
    """The ideas with a hidden detail whose preview is in a stored list of similar ideas."""
    rows = conn.execute(
        "SELECT DISTINCT i.id FROM idea_parts p CROSS JOIN LATERAL jsonb_array_elements("
        "CASE WHEN jsonb_typeof(p.value) = 'array' THEN p.value ELSE '[]'::jsonb END) m "
        "JOIN ideas i ON i.idea_id = m->'idea'->>'id' WHERE p.key = 'similar' AND EXISTS (SELECT 1 FROM hidden_details d "
        "WHERE d.idea_uuid = i.id AND d.state = 'hidden' AND d.vault_tag IS NOT NULL) "
        "AND (cardinality(%s::uuid[]) = 0 OR i.id = ANY(%s::uuid[]))",
        (only, only),
    ).fetchall()
    return [str(r["id"]) for r in rows]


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
        _changed(conn, idea_uuid, 0, 1, [])
        return 1


def _changed(conn: Conn, idea_uuid: str, values: int, copies: int, lists_on: list[str]) -> None:
    audit(conn, ACTOR, CHANGED, idea_uuid, {"values": values, "copies": copies, "lists_on": lists_on})


def _one(conn: Conn, idea_uuid: str) -> dict[str, int] | None:
    """One idea: its own copies, then its previews. None when it is gone."""
    with conn.transaction():
        desk.lock_copies(conn, idea_uuid)
        if conn.execute("SELECT 1 FROM ideas WHERE id = %s", (idea_uuid,)).fetchone() is None:
            return None
        now = desk.hidden_now(conn, idea_uuid)
        chosen = [v for v in now.values if v.chosen]
        copies, lists = 0, set[str]()
        for v in chosen:
            swept = desk._sweep(conn, idea_uuid, v.value, v.kind, found_by=v.found_by, again=True)
            copies += swept.copies
            lists.update(swept.lists)
        if now.values:
            kept = desk._sweep_previews(conn, idea_uuid, now.masker(partial(desk.own_lines, conn, idea_uuid)))
            copies += len(kept)
            lists.update(kept)
        if copies:
            _changed(conn, idea_uuid, len(chosen), copies, sorted(lists))
        gone = _gone(conn, idea_uuid)
        return {
            "values": len(chosen),
            "copies": copies,
            "still_shown": now.still_shown,
            "skipped": int(bool(gone)),
        }


def _gone(conn: Conn, idea_uuid: str) -> list[str]:
    """The details hidden again before BLD-C264, and not shown since, that are there no more; each with one audit row. A
    "Hide it" of today names the copies it masked (`other_copies`) or the one it went with: it left nothing behind."""
    rows = conn.execute(
        "SELECT * FROM (SELECT DISTINCT ON (after->>'hidden_id') after->>'hidden_id' AS hid, after->>'kind' AS kind, "
        "action, after ?| ARRAY['other_copies', 'with_hidden_id'] AS swept FROM audit_log WHERE entity = %s "
        "AND action IN ('hide.shown', 'hide.rehidden') ORDER BY after->>'hidden_id', id DESC) AS latest "
        "WHERE action = 'hide.rehidden' AND NOT swept AND NOT EXISTS "
        "(SELECT 1 FROM hidden_details d WHERE d.id::text = latest.hid)",
        (f"idea:{idea_uuid}",),
    ).fetchall()
    for r in rows:
        said = conn.execute(
            "SELECT 1 FROM audit_log WHERE entity = %s AND action = %s AND after->>'hidden_id' = %s LIMIT 1",
            (f"idea:{idea_uuid}", SKIPPED, r["hid"]),
        ).fetchone()
        if said is None:
            after = {"hidden_id": r["hid"], "kind": r["kind"], "reason_code": DETAIL_GONE}
            audit(conn, ACTOR, SKIPPED, idea_uuid, after, reason=DETAIL_GONE)
    return [str(r["hid"]) for r in rows]
