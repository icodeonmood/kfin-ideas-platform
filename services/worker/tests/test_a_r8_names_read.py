"""THROWAWAY, never merged: step 5d of r8's IT pack. With a wrong vault key the names check reads no stored text, still
writes its finishing row and is never queued again; the two reads IT pastes must tell that apart from a good run. The SQL
is read from here word for word. `hide/`, `pii/`, `core/` and `onepc/` are r8's own (2375407b). Made-up data."""

from __future__ import annotations

from typing import Any

import pytest

from core import crypto
from hide import backfill
from tests.test_hide_store import hdb, idea, made_up, message, person

pytestmark = pytest.mark.stack
__all__ = ["hdb"]

DONE = (
    "SELECT entity, to_char(at AT TIME ZONE 'Asia/Kolkata', 'DD Mon HH24:MI') AS at_ist, after FROM audit_log "
    "WHERE action = 'hide.names_backfilled' ORDER BY at"
)
STORED = "SELECT count(*) AS stored_texts FROM idea_words_sealed"


def test_a_wrong_key_finishes_with_no_text_read_and_the_reads_show_it(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert backfill.ENTITY == "job:hide.names_backfill:r8"
    assert hdb.execute(STORED).fetchone()["stored_texts"] == 0
    # nothing stored: 0 is the right answer
    assert backfill.run(hdb, {}) == {"texts": 0, "details": 0, "other_copies": 0}

    uid, code = person(hdb)
    iid = idea(hdb, code)
    message(hdb, iid, uid, f"The PAN {made_up()[1]} form came twice.")
    message(
        hdb, iid, uid, "It happens each week.", seq=2
    )  # nothing to hide in it: is it stored all the same?
    closed = idea(hdb, code, shared=True)
    message(hdb, closed, uid, "A third text, on an idea taken back.")
    hdb.execute("UPDATE ideas SET status = 'withdrawn' WHERE id = %s", (closed,))
    assert hdb.execute(STORED).fetchone()["stored_texts"] == 3

    real = crypto._raw_key
    with monkeypatch.context() as wrong:
        wrong.setattr(crypto, "_raw_key", lambda kind="data": "w" * 40 if kind == "vault" else real(kind))
        assert backfill.run(hdb, {}) == {"texts": 0, "details": 0, "other_copies": 0}
    assert backfill.queue_once(hdb) is None  # the right key is back, and the check is never queued again

    assert (
        backfill.run(hdb, {})["texts"] == 3
    )  # what a good run reads: every stored text, the withdrawn idea's too
    rows = hdb.execute(DONE).fetchall()
    assert [(r["entity"], r["after"]["texts"]) for r in rows] == [(backfill.ENTITY, n) for n in (0, 0, 3)]
    print("\nDONE:", DONE, "\nSTORED:", STORED, "\nROWS:", [dict(r) for r in rows])


def test_the_reads_can_be_pasted_inside_double_quotes() -> None:
    for sql in (DONE, STORED):
        assert not set(sql) & set('"$`!\n\\') and sql.isascii()
