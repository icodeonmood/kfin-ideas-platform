"""A value hidden on an idea, and the idea's checked files (non-negotiable 4, DEC-107, L-HIDE.rules/7; BLD-B296).

A file is read once, when it is added. A value hidden later ("Hide this", "Hide it", a find of the assistant's second
look at a text) was masked in every text of the idea, and stayed readable in the files the crew already open. Now:

1. `close`, the last step of hide's sweep, in the same transaction: every checked file of the idea closes as a file with
   a customer detail does. The crew have no row of it and cannot open it; the person who added it, the review desk and
   the Ones Committee still can. `checks.look` says it is only being looked at, so no row calls it a customer detail
   (`desk.store.closed_to_look`).
2. `look`, the job `file.look`: the stored copy is read again in the sandbox, with no model call, for the values hidden
   on the idea at that moment. Nothing there: the file opens again as it was. Something there: it stays closed, now with
   a detail found.

A hide is never missed. Its job is queued with the close, unless one is already waiting; a look that has begun reads the
hidden values only once it has hide's lock on the idea, and so after that hide. A worker that stops half-way leaves the
file closed, and the job runner picks the job up again. If no try succeeds the file stays closed as one with a detail
found. "Show it" opens no file.

A scan is read by OCR, which can take minutes, and the worker runs one job at a time. So a scan is looked at only when no
other work is due, `LONGEST_S` at most, and everything else goes first.

Not found: the value written another way ("Sharma, Rekha"), as in the texts, or a scan that OCR misreads. The payload,
the logs and the audit carry IDs, kinds and counts only (non-negotiable 3)."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from psycopg.types.json import Jsonb

from attachments import files as F
from attachments import sandbox, store
from attachments.filetype import CONTAINER, CONTAINER_TYPES, kind_before_scan
from core.config import get_settings
from core.db import Conn
from core.logging import get_logger
from desk.store import CUSTOMER_DETAIL, FILES_CHECKED, LOOK, closed_to_look, state_shown
from hide import core as hide_core
from hide import desk as hide_desk
from hide import detect
from hide import files as hide_files
from jobs.runner import HANDLERS, JobWaits

log = get_logger("files")

TURN_S, WAITING_TURN = 30, "waiting_turn"  # a scan, while other work is due
LONGEST_S = 1800  # a scan waits for its turn no longer than this: the file is closed to its crew meanwhile
STORE_S, WAITING_STORE = (
    300,
    "waiting_store",
)  # the file store does not answer: not a try, the file stays closed

# What the crew can open: the checked files, and one the old pipeline marked clean once the gatekeeper had read it
# (`attachments.files.gatekeeper_ran`). An old one it never read is its uploader's alone and stays as it is.
_OPEN = (
    "kind = 'file' AND (file_state = ANY(%(checked)s) OR (file_state IS NULL AND state = 'clean' "
    "AND checks->>'gatekeeper' = 'true'))"
)
_SCAN = "coalesce((a.checks->>'ocr')::boolean, a.checks->>'type' IN ('png', 'jpg'), false)"


def close(conn: Conn, idea_uuid: str) -> int:
    """Close the idea's checked files until each has been looked at, and queue the looks, in the caller's transaction
    and under hide's lock on the idea. Returns how many closed."""
    closed = conn.execute(
        "UPDATE attachments SET file_state = %(detail)s, state = %(old)s, checks = coalesce(checks, '{}'::jsonb) || "  # noqa: S608 (_OPEN is fixed text)
        "jsonb_build_object(%(look)s::text, jsonb_build_object('was', coalesce(file_state, 'checked'), 'at', now())) "
        f"WHERE idea_uuid = %(idea)s AND {_OPEN} RETURNING id",
        {"detail": CUSTOMER_DETAIL, "old": F.old_state(CUSTOMER_DETAIL), "look": LOOK, "idea": idea_uuid,
         "checked": list(FILES_CHECKED)},
    ).fetchall()  # fmt: skip
    # A look still waiting reads this hide's value too. One that is running may not, so a file closed before gets one more.
    conn.execute(
        "INSERT INTO jobs (type, payload) "  # noqa: S608 (_SCAN is fixed text)
        f"SELECT %(job)s, jsonb_build_object('attachment_id', a.id, 'scan', {_SCAN}) FROM attachments a "
        "WHERE a.idea_uuid = %(idea)s AND a.kind = 'file' AND a.file_state = %(detail)s "
        "AND a.checks->%(look)s::text IS NOT NULL AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.type = %(job)s "
        "AND j.state = 'queued' AND j.payload->>'attachment_id' = a.id) ORDER BY a.id",
        {"job": F.LOOK_JOB, "idea": idea_uuid, "detail": CUSTOMER_DETAIL, "look": LOOK},
    )
    if closed:
        F._audit(
            conn, F.SYSTEM, "file.closed_to_look", idea_uuid, {"file_ids": [str(r["id"]) for r in closed]}
        )
        log.info("files.closed_to_look", idea_id=idea_uuid, count=len(closed))
    return len(closed)


def kind_of(row: dict[str, Any], data: bytes) -> str:
    """What to read the stored copy as: the type its check found, and a ZIP-family file by its directory, as the check
    did; by its bytes for a row with no type kept."""
    kind = str((row.get("checks") or {}).get("type") or kind_before_scan(data, str(row["name"])) or "")
    return CONTAINER if kind in CONTAINER_TYPES else kind


def _others_due(conn: Conn) -> bool:
    """Work this worker can do now that is not another look at a scan."""
    return (
        conn.execute(
            "SELECT 1 FROM jobs WHERE state = 'queued' AND run_at <= now() AND type = ANY(%s) "
            "AND NOT (type = %s AND payload->>'scan' = 'true') LIMIT 1",
            (sorted(HANDLERS), F.LOOK_JOB),
        ).fetchone()
        is not None
    )


_ROW = (
    "SELECT id, idea_uuid, name, store_key, masked_store_key, file_state, checks, "
    "(checks->%s::text->>'at')::timestamptz < now() - make_interval(secs => %s) AS overdue FROM attachments WHERE id = %s"
)


def _load(conn: Conn, att_id: str, *, lock: bool = False) -> dict[str, Any] | None:
    row = conn.execute(_ROW + (" FOR UPDATE" if lock else ""), (LOOK, LONGEST_S, att_id)).fetchone()
    return dict(row) if row else None


def _sought(conn: Conn, idea_uuid: str) -> list[hide_desk.HiddenValue]:
    """What a file is read for: what is hidden on the idea now, but of the names only the rules found just those in our name
    tables, also inside a longer find ("Sunita Joshi" of "Jaipur Sunita Joshi", BLD-C272). The rules take "Groww" beside a
    number for a name, and such a one is not looked for in a new file either (`hide.core.carried_values`)."""
    return [
        v
        for v in hide_desk.hidden_now(conn, idea_uuid).values
        if v.chosen or v.found_by != "patterns" or v.kind != "name" or detect.in_name_tables(v.value)
    ]


def look(conn: Conn, att_id: str, *, scan: bool = False) -> str:
    """Read one closed file for the values hidden on its idea, and open it again when none is there. Returns the state
    it is in. A file that is gone, or not closed for a look, is left as it is. Raises `JobWaits` (not a try) for a scan
    while other work is due and while the file store does not answer."""
    first = _load(conn, att_id)
    if first is None:
        return "missing"
    idea = str(first["idea_uuid"])
    with conn.transaction():  # a hide that has closed the file and is not yet stored ends first
        hide_core.lock(conn, idea)
        row = _load(conn, att_id)
    if row is None:
        return "missing"
    if not closed_to_look(row):
        return str(row["file_state"])
    if scan and not row["overdue"] and _others_due(conn):
        raise JobWaits(TURN_S, WAITING_TURN)
    try:  # the copy people open, as `files.content` serves it
        data = store.get(get_settings().s3_bucket_clean, row["masked_store_key"] or row["store_key"])
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
            return _stays_closed(conn, att_id, "no_copy")
        raise JobWaits(STORE_S, WAITING_STORE) from None
    except BotoCoreError:
        raise JobWaits(STORE_S, WAITING_STORE) from None
    try:
        got = F._extract(kind_of(row, data), data, tuple(F.MIME))
    except sandbox.ExtractionFailed as exc:
        raise LookupError(f"look_{exc.code}") from None  # a try, with its reason kept as the job's code
    pages = hide_files.finder(got.pieces)
    for v in _sought(conn, idea):
        pages(v.value)  # a long text takes a while to read: before the lock, and kept for after it
    with conn.transaction():
        hide_core.lock(conn, idea)  # before the file's row, as the check takes them (BLD-C228)
        live = _load(conn, att_id, lock=True)
        if live is None:
            return "missing"
        if not closed_to_look(live):
            return str(live["file_state"])
        # Read under the lock: what was hidden while the file was being read is looked for too.
        there = [v for v in _sought(conn, idea) if pages(v.value)]
        for v in there:
            hide_desk._copy_detail(conn, idea, "file", att_id, v.kind, v.value, v.found_by)
        found = list(dict.fromkeys((v.kind, page) for v in there for page in pages(v.value)))
        state = CUSTOMER_DETAIL if there else str(state_shown(live))
        conn.execute(
            "UPDATE attachments SET file_state = %s, state = %s, checks = (checks - %s::text) || %s WHERE id = %s",
            (state, F.old_state(state), LOOK,
             Jsonb({"result": "found", "found": hide_files.FileFinds(found).codes()} if there else {}), att_id),
        )  # fmt: skip
        F._audit(conn, F.SYSTEM, "file.looked_at", idea,
                 {"file_id": att_id, "state": state, "kinds": sorted({v.kind for v in there}), "count": len(there)})  # fmt: skip
    log.info("files.looked_at", attachment_id=att_id, file_state=state, hidden_count=len(there))
    return state


def _stays_closed(conn: Conn, att_id: str, code: str) -> str:
    """Nobody can say what is in the file: it stays closed, as one with a detail found. Its row has the found line
    without a kind, "Only you, the review desk and the Ones Committee can open it.", and the person who added it can
    remove it and add it again."""
    with conn.transaction():
        row = _load(conn, att_id, lock=True)
        if row is None:
            return "missing"
        if not closed_to_look(row):
            return str(row["file_state"])
        conn.execute(
            "UPDATE attachments SET checks = (checks - %s::text) || jsonb_build_object('result', %s::text) WHERE id = %s",
            (LOOK, code, att_id),
        )
        F._audit(conn, F.SYSTEM, "file.looked_at", str(row["idea_uuid"]),
                 {"file_id": att_id, "state": CUSTOMER_DETAIL, "result": code})  # fmt: skip
    log.error("files.look_failed", attachment_id=att_id, reason_code=code)
    return CUSTOMER_DETAIL


def gave_up(conn: Conn, att_id: str) -> None:
    """The look failed on its last try."""
    _stays_closed(conn, att_id, "look_failed")
