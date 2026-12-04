"""BLD-F121 against a migrated test database: the stored-words pass reads the texts that are kept only as their masked copy,
the review desk's own texts and the names of files, and hides in them what today's rules find (L-HIDE.detect, L-HIDE.files,
non-negotiable 4). Each is written here as r8 wrote it. No model call. Values are made up for each test."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest

from attachments.files import _next_id
from core.db import connect
from desk import asking, merging
from desk import text_recheck as tr
from hide import backfill, desk, show, stored
from hide import detect as hide_detect
from hide.core import carried_marks, details_for, lock
from hide.detect import mask
from hide.files import hide_name
from pii.patterns import scan
from pii.vectors import in_script
from tests import helpers
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes what the helpers made)
from tests.test_1pc_desk_b278_text_recheck_db import (
    TEXTS,
    T,
    cast,
    gatekeeper,
    repo,
    switches,
    text_of,
    write_all,
)
from tests.test_bld_f119_hindi_numbers import digits, r8_rules
from tests.test_hide_store import hdb, idea, masked_message, message, pass_counts, person

pytestmark = pytest.mark.stack

__all__ = ["cast", "gatekeeper", "hdb", "repo", "switches"]  # the fixtures, used by name

NAME = "Sunita Joshi"  # a given name and a surname in our tables


@contextmanager
def written_under_r8() -> Iterator[None]:
    with pytest.MonkeyPatch.context() as mp:
        rules = r8_rules()
        mp.setattr(hide_detect, "scan", lambda text, **kw: scan(text, rules=rules, **kw))
        yield


def a_folio() -> tuple[str, str]:
    """(in Hindi digits, its mask)."""
    folio = in_script(f"{digits(7)}/89")
    return folio, mask("folio", folio)


def title_of(db: Any, iid: str) -> str:
    return str(db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"])


def rows_of(db: Any, iid: str, source: str, source_id: str) -> list[tuple[Any, ...]]:
    return [
        (d["kind"], d["masked"], d["state"], d["span_start"], d["found_by"])
        for d in details_for(db, iid, source, source_id)
    ]


# ---- the review desk's texts ---------------------------------------------------------------------------------------


def desk_texts(db: Any, cast: dict[str, Any], said: str, keep: str) -> tuple[str, list[str], tr.Text]:
    """The five desk texts, each with `said` in it as r8 left it, and then only `keep`'s: the others are written over, so
    that what the pass finds comes from that one. Returns (the idea, both ideas, the text)."""
    both = [str(cast["idea"]["id"]), str(cast["ravis"]["id"])]
    with written_under_r8():
        write_all(db, cast, said)
    texts = tr.stored(db, both)
    assert {t.table for t in texts} == set(TEXTS)
    for t in texts:
        assert said in text_of(db, t.table, t.row_id)
        if t.table != keep:
            tr.write(db, t, "Nothing to hide in this one.")
    return both[0], both, next(t for t in texts if t.table == keep)


@pytest.mark.parametrize("table", TEXTS)
def test_bld_f121_the_pass_hides_in_each_desk_text_what_r8_left_in_it_once(
    db: Any, cast: dict[str, Any], gatekeeper: dict[str, Any], table: str
) -> None:
    folio, masked = a_folio()
    iid, both, t = desk_texts(db, cast, f"फोलियो {folio}", table)
    before = text_of(db, table, t.row_id)
    db.execute("UPDATE ideas SET title = %s WHERE id = %s", (f"{folio} is stuck", iid))

    out = backfill.run(db, {"ideas": both})

    after = text_of(db, table, t.row_id)
    assert masked in after and folio not in after and before.split(folio)[0] == after.split(masked)[0]
    assert title_of(db, iid) == f"{masked} is stuck"  # a number is masked in every copy of the idea
    assert out["desk_texts"] == len(TEXTS) and out["details"] >= 1 and out["other_copies"] == 1
    assert ("folio", masked, "hidden", None, "patterns") in rows_of(db, iid, "desk", t.detail_id)
    assert helpers.tables_containing(db, folio) == []
    assert gatekeeper["asked"] == []

    again = backfill.run(db, {"ideas": both})
    assert (again["desk_texts"], again["details"], again["other_copies"]) == (len(TEXTS), 0, 0)
    assert text_of(db, table, t.row_id) == after


def test_bld_f121_a_sweep_and_the_pass_give_a_desk_text_the_same_id(
    db: Any, cast: dict[str, Any], gatekeeper: dict[str, Any]
) -> None:
    """Two ids would give one value two rows in the list the sharer reads."""
    name = gatekeeper["name"]
    write_all(db, cast, name)
    texts = tr.stored(db, [str(cast["idea"]["id"])])
    with db.transaction():
        lock(db, str(cast["idea"]["id"]))
        desk._sweep(db, str(cast["idea"]["id"]), name, "name", found_by="patterns")
    assert {t.table for t in texts} == set(TEXTS)
    for t in texts:
        assert rows_of(db, t.idea_uuid, "desk", t.detail_id), t.table


def test_bld_f121_a_word_that_is_no_persons_name_is_hidden_in_the_desks_text_alone(
    db: Any, cast: dict[str, Any], gatekeeper: dict[str, Any]
) -> None:
    """The rules take "Groww" for a name beside a folio. In the desk's text it hides, as in one written today. It does not
    spread to the title, and the customer's name does."""
    folio, masked = a_folio()
    iid, both, t = desk_texts(db, cast, f"फोलियो {folio} {NAME} (Groww)", "idea_decisions")
    db.execute("UPDATE ideas SET title = %s WHERE id = %s", (f"{NAME} waits on Groww", iid))

    backfill.run(db, {"ideas": both})

    after = text_of(db, t.table, t.row_id)
    assert masked in after and NAME not in after and "Groww" not in after
    assert title_of(db, iid) == f"{mask('name', NAME)} waits on Groww"


def test_bld_f121_a_value_the_sharer_shows_stays_in_what_was_made_from_their_words(
    db: Any, cast: dict[str, Any], gatekeeper: dict[str, Any]
) -> None:
    folio, masked = a_folio()
    iid, both, t = desk_texts(db, cast, f"फोलियो {folio}", "idea_worth")
    sharer = str(cast["kavya"]["id"])
    mid, out = message(db, iid, sharer, f"फोलियो {folio} is one I made up", seq=99)
    show(db, iid, str(out.details[0]["id"]), reason="made_up_example", by=sharer)
    db.execute("UPDATE ideas SET title = %s WHERE id = %s", (f"{folio} is stuck", iid))

    backfill.run(db, {"ideas": both})

    assert masked in text_of(db, t.table, t.row_id)  # as in a desk text written today
    assert title_of(db, iid) == f"{folio} is stuck" and folio in masked_message(db, mid)


def test_bld_f121_a_queued_question_is_not_read(
    db: Any, cast: dict[str, Any], gatekeeper: dict[str, Any]
) -> None:
    """Nobody but its reviewer reads it, and Send hides it again."""
    q = {"part": "often", "text": "How often did they ring about R07?"}
    asking.save_queue(db, cast["idea"]["idea_id"], cast["meera"]["id"],
                      {"questions": [q], "time_to_answer": "3d", "base": 0}, T)  # fmt: skip
    assert tr.stored(db, [str(cast["idea"]["id"])]) == []


def test_bld_f121_a_merges_note_waits_for_the_locks_of_both_its_ideas(
    db: Any, cast: dict[str, Any], gatekeeper: dict[str, Any], test_database: str
) -> None:
    """It is read on both, and a sweep of either one writes it."""
    merging.desk_merge(db, cast["idea"]["idea_id"], cast["meera"]["id"],
                       {"other_idea_id": cast["ravis"]["idea_id"], "lead": "this", "note": "You both found the same gap."},
                       T)  # fmt: skip
    lead, joined = str(cast["idea"]["id"]), str(cast["ravis"]["id"])
    (t,) = [t for t in tr.stored(db, [lead]) if t.table == "merges"]
    assert (t.idea_uuid, t.other_idea) == (lead, joined)
    other = connect(helpers.db_url(test_database), autocommit=True)
    try:
        for held in (lead, joined):
            with other.transaction():
                lock(other, held)
                with pytest.raises(psycopg.errors.LockNotAvailable), db.transaction():
                    db.execute("SET LOCAL lock_timeout = '300ms'")
                    stored.desk_text(db, t)
    finally:
        other.close()
    assert stored.desk_text(db, t) == (0, 0)


def test_bld_f121_a_desk_text_that_will_not_open_is_counted_and_the_others_are_read(
    db: Any, cast: dict[str, Any], gatekeeper: dict[str, Any]
) -> None:
    folio, masked = a_folio()
    _, both, t = desk_texts(db, cast, f"फोलियो {folio}", "idea_worth")
    db.execute(
        "UPDATE idea_decisions SET reason_encrypted = %s WHERE idea_uuid = ANY(%s::uuid[])", (b"\x00", both)
    )
    out = backfill.run(db, {"ideas": both})
    assert (out["desk_texts"], out["unreadable"], out["failed"]) == (len(TEXTS) - 1, 1, 0)
    assert masked in text_of(db, t.table, t.row_id)


# A row's ID with a run of digits in it that the rules read as an Aadhaar number. A log line keeps an ID that stands alone
# and refuses one with a word beside it, as 134 of 20,000 made-up IDs were (train 61's red run).
READ_AS_AADHAAR = "8009c174-9076-4201-9469-47b372314267"


@pytest.mark.parametrize("fails", [False, True])
def test_bld_f124_the_log_names_a_desk_texts_table_and_its_id_apart(
    db: Any,
    cast: dict[str, Any],
    gatekeeper: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    fails: bool,
) -> None:
    _, both, t = desk_texts(db, cast, f"फोलियो {a_folio()[0]}", "decision_reversals")
    db.execute(
        "UPDATE decision_reversals SET id = %s, note_encrypted = %s WHERE id = %s",
        (READ_AS_AADHAAR, b"\x00", t.row_id),
    )
    real = stored.desk_text

    def breaks(conn: Any, text: tr.Text) -> tuple[int, int] | None:
        if text.row_id == READ_AS_AADHAAR:
            raise ValueError("made up")
        return real(conn, text)

    if fails:
        monkeypatch.setattr(stored, "desk_text", breaks)
        with pytest.raises(LookupError, match=r"^names_backfill_incomplete$"):
            backfill.run(db, {"ideas": both})
    else:
        out = backfill.run(db, {"ideas": both})
        assert (out["desk_texts"], out["unreadable"], out["failed"]) == (len(TEXTS) - 1, 1, 0)

    event = "hide.stored_failed" if fails else "hide.stored_unreadable"
    (line,) = [r for r in caplog.records if r.getMessage() == event]
    assert line.fields == {
        "idea_id": t.idea_uuid,
        "source_code": "decision_reversals",
        "stored_id": READ_AS_AADHAAR,
        **({"error_type": "ValueError"} if fails else {}),
    }


# ---- the names of files --------------------------------------------------------------------------------------------


def a_file(db: Any, iid: str, uid: str, code: str, name: str, *, hide: bool = True) -> str:
    """A checked file with its name as r8 stored it. `hide` false: as it was typed. Returns its id."""
    att = _next_id(db)
    if hide:
        with written_under_r8():
            name = hide_name(db, iid, name, by=uid, att_id=att)
    db.execute(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, uploaded_by_user, name, mime, bytes, store_key, "
        "state, kind, file_state) VALUES (%s, %s, %s, %s, %s, 'application/pdf', 1200, %s, 'clean', 'file', 'checked')",
        (att, iid, code, uid, name, f"files/{att}"),
    )
    return att


def name_of(db: Any, att: str) -> str:
    return str(db.execute("SELECT name FROM attachments WHERE id = %s", (att,)).fetchone()["name"])


def test_bld_f121_the_pass_hides_in_a_files_name_what_r8_left_in_it_once(hdb: Any) -> None:
    """What r8 hid in the same name stays as it is, with its row."""
    db = hdb
    folio, masked = a_folio()
    pan = "ABCPK" + digits(4) + "F"
    uid, code = person(db)
    iid = idea(db, code, title=f"{folio} is stuck")
    att = a_file(db, iid, uid, code, f"PAN {pan} फोलियो {folio}.pdf")
    assert name_of(db, att) == f"PAN {mask('pan', pan)} फोलियो {folio}.pdf"
    (kept,) = rows_of(db, iid, "file", f"{att}:name")

    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(file_names=1, details=1, other_copies=1)

    assert name_of(db, att) == f"PAN {mask('pan', pan)} फोलियो {masked}.pdf"
    assert rows_of(db, iid, "file", f"{att}:name") == [kept, ("folio", masked, "hidden", None, "patterns")]
    assert title_of(db, iid) == f"{masked} is stuck"
    assert helpers.tables_containing(db, folio) == []

    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(file_names=1)
    assert len(rows_of(db, iid, "file", f"{att}:name")) == 2


def test_bld_f121_a_name_with_nothing_to_hide_stays_as_it_is(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    att = a_file(db, iid, uid, code, "R07 SMS codes, Vizag branch.pdf")
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(file_names=1)
    assert name_of(db, att) == "R07 SMS codes, Vizag branch.pdf"


def test_bld_f121_what_the_person_hid_in_another_text_is_hidden_in_their_files_name(hdb: Any) -> None:
    """As in a file they add now (BLD-C265), and not in a colleague's. It counts as carried there, not as chosen."""
    db = hdb
    uid, code = person(db)
    colleague, their_code = person(db)
    iid = idea(db, code)
    mine = a_file(db, iid, uid, code, f"{NAME} form.pdf", hide=False)
    theirs = a_file(db, iid, colleague, their_code, f"{NAME} form.pdf", hide=False)
    message(db, iid, uid, f"Folio {digits(7)}/89 belongs to {NAME}.")

    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=1, file_names=2, details=1)

    assert name_of(db, mine) == f"{mask('name', NAME)} form.pdf" and name_of(db, theirs) == f"{NAME} form.pdf"
    (row,) = details_for(db, iid, "file", f"{mine}:name")
    assert carried_marks(db, iid, [row]) == {str(row["id"]): "carried"}
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=1, file_names=2)
