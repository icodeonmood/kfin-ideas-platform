"""The stored-words pass, called the names backfill since BLD-C252 (DEC-142, the product lead's choice of 27 Nov,
option B): a pass, with no model call, that hides in texts already stored what today's rules find and the rules of
their day did not (L-HIDE.detect, DEC-103): numbers (`pii/patterns.yaml`), and names beside another hidden detail in
their sentence. It applies every rule each time, and runs once for each set of them (`RULES`, BLD-C263):

- r7: a known given name and surname typed in lower case (BLD-C251), and a name written in Devanagari (BLD-C247).
- r8: a name after a title or initials, "Dr. Ramesh Verma" (BLD-C256, BLD-C259), and one written with ऩ, ऱ or ऴ.
- r9: a number in the digits of an Indian script, or beside a word like "फोलियो" or "khata" (BLD-F119), and the name
  beside such a number. In stored links too, read as typed and decoded, in files' names and in the review desk's own texts
  (BLD-F121), and in the words about an idea that the assistant wrote (BLD-F120).
- r9: what each person hid in their other texts on the idea (BLD-C265), and a message's stored English copy.
- r9: a customer whose last name is also a client's short name (BLD-C276), and about 6,700 more names (BLD-C274).
- r9.3: a word in both name tables, a given name and a surname, with the capitalised word before it and the one after
  it (BLD-C281); and a name whose pieces the person shows is left shown, not hidden again whole (BLD-C271).
- r9.4: a customer's name in the same capitalised run as a colleague's, cut at the colleague and hidden; the colleague
  is never hidden (BLD-F128). A name the rules hide beside a detail, where the same text says it again (BLD-C269); and
  "Kumar Sharma" of a hidden "Ravi Kumar Sharma" (BLD-C290). A name after a title or an initial typed right after an
  email or a mark, with no space: "asha40@gmail.com/R. Subbulakshmi" (BLD-C291, C269's part 3).

How it runs:

- Queued when the worker starts (`queue_once`, from `service/__main__.py`), under the dedupe key
  `hide.names_backfill`, until a full run with this set of rules has finished: its audit row `hide.names_backfilled` on
  `job:hide.names_backfill:<RULES>`. r7's row has no rule set in its name, so it does not count for r8. The job's type
  and dedupe key stay the same for every set: a job left over from the release before is run by this code and counts.
  A run limited to some ideas (`payload["ideas"]`, for tests) audits on `job:hide.names_backfill:<RULES>:ideas` and
  does not count.
- Runs `core._hide` on every sealed text (`idea_words_sealed`, the person's own words, worker only) with the
  gatekeeper left out and without sealing again: no model call, whatever `ai.all` says, and `gatekeeper_done_at` stays
  as it was, so the gatekeeper's re-check of the texts written while the assistant was off (BLD-C231) still runs once
  it is on. It only adds (`add_only`): a detail not found again (the gatekeeper's, which it does not ask; one the
  person chose to show) stays as it was.
- Then, as that re-check does (`recheck.settle`), the text's masked copy is rebuilt and each new detail is masked in
  every other copy of the idea.
- One text at a time, each in its own transaction: the same hide locks as the re-check, then the words read again
  under them, so an edit made meanwhile is the one hidden. A text or idea removed since is skipped.
- It changes nothing on a server started with another key than the texts were sealed with (`keys.check`, BLD-F121).
- A text that will not open, or whose idea holds a hidden value that will not, is logged by its ids, counted as
  `unreadable` and left as it is: nothing can be read in it, today or on the next start. Any other error on a text rolls
  that text back and is counted as `failed`; the pass goes on with the others, writes no audit row and fails at its end
  (`names_backfill_incomplete`), so the runner tries again and the next start queues it (BLD-F121).
- A sealed row's key is turned back into its caller's source id (`caller_id`) before anything reads by it, as the
  re-check sweep does: a team-up decline reason or a draft's ask is kept under the idea's uuid.
- Logs and audits counts only: texts, links, file names, desk texts and ideas read, new details, other copies changed,
  unreadable, failed. Safe to run again: a detail hidden before is found again with its own vault tag and is not new, and a
  mask is not a find, so a second run changes nothing in a person's own words. In what is read as it stands (a desk text, a
  file's name, the words about an idea) it can hide a little more, never less: a new mask can be the detail that a name
  beside it needed.
- The stored links come after the sealed words, then the files' names and the review desk's texts, and last the words about
  each idea, all its texts in one transaction (`hide/stored.py`).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any

from psycopg.types.json import Jsonb

from core.crypto import CryptoError
from core.db import Conn
from core.logging import get_logger
from hide import core, keys, recheck, stored
from hide.core import SEALED_SOURCES, HideError, _hide, caller_id, details_for, is_uuid, own_words

log = get_logger("hide")

JOB = "hide.names_backfill"
DONE = "hide.names_backfilled"  # the audit row that says it has finished
ACTOR = "system:hide"
# The set of rules the pass applies. Change it whenever the rules in `hide/detect.py`, `pii/detect.py` or
# `pii/patterns.yaml` come to find more: the pass then runs once more, on the worker's next start (BLD-C263).
# r9.3 is BLD-C281 and BLD-C271 in one train (lane E, W-680): C271 first, so that the pass does not hide again a name
# whose two pieces a person shows (BLD-C270).
# r9.4 is BLD-F128 (T84), BLD-C269 with BLD-C290, and BLD-C291 (part 3; lane E, W-762).
RULES = "r9.4"
ENTITY = f"job:{JOB}:{RULES}"  # a full run's audit row; a run limited to some ideas audits on SOME
SOME = f"{ENTITY}:ideas"

COUNTS = (
    "texts", "links", "file_names", "desk_texts", "ideas", "details", "other_copies", "unreadable", "failed",
)  # fmt: skip

Work = Callable[
    [], tuple[int, int] | None
]  # reads one stored text: (new details, other copies changed), None when gone


def queue_once(conn: Conn) -> int | None:
    """Queue the backfill unless a full run with this set of rules has finished before, or it is queued or running
    already (the jobs' dedupe index). Returns the job's id, or None when nothing was queued."""
    if conn.execute(
        "SELECT 1 FROM audit_log WHERE action = %s AND entity = %s LIMIT 1", (DONE, ENTITY)
    ).fetchone():
        return None
    from jobs.runner import enqueue

    return enqueue(conn, JOB, {}, dedupe_key=JOB)


def run(conn: Conn, payload: dict[str, Any]) -> dict[str, int]:
    """Every sealed text, then every stored link, file's name, desk text and idea, oldest first; `payload["ideas"]`, when given,
    limits it to those ideas (the worker queues `{}`: all of them). Returns the counts it audits. Raises a LookupError when
    the stored texts do not open with this server's keys, before anything is read, and when a text failed, after all the
    others are done."""
    from desk import text_recheck

    only = [str(i) for i in payload.get("ideas") or [] if is_uuid(str(i))]
    keys.check(conn, only)
    rows = conn.execute(
        "SELECT id, idea_uuid, source, source_id, owner_user_id FROM idea_words_sealed "
        "WHERE source = ANY(%s) AND (cardinality(%s::uuid[]) = 0 OR idea_uuid = ANY(%s::uuid[])) "
        "ORDER BY created_at, idea_uuid, source, source_id",
        (list(SEALED_SOURCES), only, only),
    ).fetchall()
    counts = dict.fromkeys(COUNTS, 0)

    def read(kind: str, work: Work, idea_uuid: str, source: str, stored_id: int | str) -> None:
        done = _tried(conn, work, counts, idea_uuid, source, stored_id)
        if done is not None:
            counts[kind] += 1
            counts["details"] += done[0]
            counts["other_copies"] += done[1]

    for r in rows:
        idea_uuid, source = str(r["idea_uuid"]), str(r["source"])
        source_id = caller_id(idea_uuid, source, str(r["source_id"])) if is_uuid(idea_uuid) else ""
        work = partial(_one, conn, idea_uuid, source, source_id, str(r["owner_user_id"]))
        read("texts", work, idea_uuid, source, r["id"])
    for att_id, idea_uuid in stored.attachments_on(conn, only, are_links=True):
        read("links", partial(stored.link, conn, att_id, idea_uuid), idea_uuid, "link", att_id)
    for att_id, idea_uuid in stored.attachments_on(conn, only, are_links=False):
        read("file_names", partial(stored.file_name, conn, att_id, idea_uuid), idea_uuid, "file", att_id)
    for t in text_recheck.stored(conn, only):
        read("desk_texts", partial(stored.desk_text, conn, t), t.idea_uuid, t.table, t.row_id)
    for idea_uuid in stored.ideas(conn, only):
        closed = partial(_unreadable, counts, idea_uuid, "version")
        read("ideas", partial(stored.idea_lines, conn, idea_uuid, closed), idea_uuid, "idea", idea_uuid)
    log.info(
        "hide.names_backfilled", checked_count=counts["texts"], link_count=counts["links"],
        file_count=counts["file_names"], desk_count=counts["desk_texts"], idea_count=counts["ideas"],
        hidden_count=counts["details"], other_copies=counts["other_copies"],
        unreadable_count=counts["unreadable"], failed_count=counts["failed"],
    )  # fmt: skip
    if counts["failed"]:
        raise LookupError("names_backfill_incomplete")
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity, after) VALUES (%s, %s, %s, %s)",
        (ACTOR, DONE, SOME if only else ENTITY, Jsonb(counts)),
    )
    return counts


def _tried(
    conn: Conn, work: Work, counts: dict[str, int], idea_uuid: str, source: str, stored_id: int | str
) -> tuple[int, int] | None:
    """One text's work, in its own transaction. None when it was skipped, will not open or failed: the last two are rolled
    back, logged and counted. `stored_id`: its row in `idea_words_sealed`, or the link's or file's id, or the desk text's in
    the table `source` names. It is always the bare id: the log refuses one with a word beside it when its digits look like
    a phone or account number (BLD-F124)."""
    try:
        return work()
    except CryptoError:
        _unreadable(counts, idea_uuid, source, stored_id)
    except Exception as exc:
        if conn.closed:
            raise  # nothing after it could run either
        counts["failed"] += 1
        log.error(
            "hide.stored_failed", idea_id=idea_uuid, source_code=source, stored_id=stored_id,
            error_type=type(exc).__name__,
        )  # fmt: skip
    return None


def _unreadable(counts: dict[str, int], idea_uuid: str, source: str, stored_id: int | str) -> None:
    counts["unreadable"] += 1
    log.error("hide.stored_unreadable", idea_id=idea_uuid, source_code=source, stored_id=stored_id)


def _one(conn: Conn, idea_uuid: str, source: str, source_id: str, owner: str) -> tuple[int, int] | None:
    """One sealed text, as `recheck.run` handles it but with the gatekeeper left out, adding only. `source_id` is the
    caller's (`caller_id`). None when the text or its idea is gone; CryptoError when the words will not open."""
    if (
        not is_uuid(idea_uuid)
        or not source_id
        or conn.execute("SELECT 1 FROM ideas WHERE id = %s", (idea_uuid,)).fetchone() is None
    ):
        return None
    keys = sorted({idea_uuid.lower(), *recheck._also_locked(conn, idea_uuid, source, source_id)})
    try:
        with conn.transaction():
            for key in keys:
                core.lock(conn, key)
            # Read under the locks: `_hide` here does not seal again, so the words it places details on must be the
            # ones stored now, not the ones before an edit that took the lock first.
            words = own_words(conn, source, source_id, idea_uuid=idea_uuid)
            if words is None:
                if core.has_words(conn, source, source_id, idea_uuid=idea_uuid):
                    raise CryptoError("open_failed")
                return None  # the text was removed since
            before = {str(d["vault_tag"]) for d in details_for(conn, idea_uuid, source, source_id)}
            done, kept = _hide(
                conn,
                idea_uuid,
                words,
                by=owner,
                source=source,
                source_id=source_id,
                gatekeeper=False,
                seal=False,
                add_only=True,
            )
            return recheck.settle(
                conn, idea_uuid, source, source_id, words, done.masked, kept, before, by=owner
            )
    except HideError as gone:
        if gone.status == 404:
            return None  # its idea went meanwhile: nothing to do for it
        raise
