"""The one-time job for ideas where a value was hidden before BLD-C264 (non-negotiable 4). Until then "Hide it" masked
only the text the detail sits in, so a title, a part, a receipt or a colleague's stored preview made while it was shown
kept the value; the desk's "Hide this" missed the stored previews. The `hide.rehidden` and `hide.desk_hidden` audit rows
say which ideas. No model call; IDs and counts only in the log and the audit row.

Synthetic values, made up for each test (non-negotiable 11)."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from core import killswitch
from hide import core as hide_core
from hide import desk, desk_hide, hide_message, rehidden, show
from hide.core import details_for, scope_for
from jobs.runner import HANDLERS
from onepc.context import seal_text
from tests import helpers
from tests.test_hide_store import (
    count,
    hdb,
    idea,
    made_up,
    made_up_name,
    masked_message,
    message,
    person,
)

__all__ = ["hdb"]  # the fixture, used by name

pytestmark = pytest.mark.stack

# Lane A's count read for IT: how many details were hidden again, on how many ideas, and how many of those were sent.
COUNT_FOR_IT = (
    "SELECT count(*) AS hidden_again, count(DISTINCT a.entity) AS ideas, count(DISTINCT a.entity) FILTER "
    "(WHERE i.idea_id IS NOT NULL) AS already_sent, to_char(min(a.at) AT TIME ZONE 'Asia/Kolkata', 'DD Mon HH24:MI') "
    "AS first_ist, to_char(max(a.at) AT TIME ZONE 'Asia/Kolkata', 'DD Mon HH24:MI') AS last_ist FROM audit_log a "
    "LEFT JOIN ideas i ON a.entity = 'idea:' || i.id::text WHERE a.action = 'hide.rehidden'"
)


def _old_hide_it(db: Any, iid: str, hid: str, uid: str) -> None:
    """What "Hide it" did before BLD-C264: the detail, the text it sits in, and the audit row."""
    with db.transaction():
        hide_core.lock(db, iid)
        row = dict(db.execute("SELECT * FROM hidden_details WHERE id = %s", (hid,)).fetchone())
        new = desk._rehide(db, row)
        desk._rewrite(db, iid, new, lambda: details_for(db, iid, str(new["source"]), str(new["source_id"])))
        hide_core.audit(db, uid, "hide.rehidden", iid, {"hidden_id": hid, "kind": new["kind"]})


def _left_behind(db: Any, *, shared: bool) -> dict[str, str]:
    """An idea as the old "Hide it" left it: the message is masked, the copies made meanwhile are not."""
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code, shared=shared)
    mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    row = db.execute(
        "SELECT id FROM hidden_details WHERE idea_uuid = %s AND kind = 'name' AND source_id = %s", (iid, mid)
    ).fetchone()
    hid = str(row["id"])
    show(db, iid, hid, reason="made_up_example", by=uid)
    db.execute("UPDATE ideas SET title = %s WHERE id = %s", (f"Refunds for {name} are late", iid))
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value, source_quote) VALUES (%s, 'often', 'filled', %s, %s)",
        (iid, Jsonb(f"Each time {name.lower()} calls"), f"belongs to {name}"),
    )
    _old_hide_it(db, iid, hid, uid)
    assert name not in masked_message(db, mid) and helpers.tables_containing(db, name) != []
    return {"iid": iid, "uid": uid, "hid": hid, "mid": mid, "name": name}


@pytest.mark.parametrize("shared", [False, True])
@pytest.mark.parametrize("assistant", ["on", "off"])
def test_bld_c264_the_job_puts_right_an_idea_the_old_hide_it_left(
    hdb: Any, shared: bool, assistant: str, caplog: pytest.LogCaptureFixture
) -> None:
    db = hdb
    db.execute("UPDATE kill_switches SET state = %s WHERE name = 'ai.all'", (assistant,))
    killswitch.clear_cache()
    caplog.set_level(logging.DEBUG)
    before = db.execute(COUNT_FOR_IT).fetchone()
    w = _left_behind(db, shared=shared)
    name = w["name"]
    read = db.execute(COUNT_FOR_IT).fetchone()
    assert [read[k] - before[k] for k in ("hidden_again", "ideas", "already_sent")] == [1, 1, int(shared)]
    assert read["first_ist"] and read["last_ist"]
    calls = count(db, "SELECT count(*) AS n FROM llm_calls WHERE ref_id = %s", scope_for(w["iid"]))
    details = count(db, "SELECT count(*) AS n FROM hidden_details WHERE idea_uuid = %s", w["iid"])

    out = rehidden.run(db, {"ideas": [w["iid"]]})

    assert out["ideas"] == 1 and out["copies"] == 2 and out["values"] >= 1 and out["still_shown"] == 0
    assert helpers.tables_containing(db, name) == [] and helpers.tables_containing(db, name.lower()) == []
    assert count(db, "SELECT count(*) AS n FROM llm_calls WHERE ref_id = %s", scope_for(w["iid"])) == calls
    assert count(db, "SELECT count(*) AS n FROM hidden_details WHERE idea_uuid = %s", w["iid"]) == details
    audit = db.execute(
        "SELECT actor, entity, after FROM audit_log WHERE action = %s ORDER BY id DESC LIMIT 1",
        (rehidden.DONE,),
    ).fetchone()
    assert audit["entity"] == rehidden.SOME and audit["after"] == out
    assert all(isinstance(n, int) for n in out.values())
    logged = " ".join(str(r.__dict__) for r in caplog.records)
    assert caplog.records and name not in logged and name.lower() not in logged

    again = rehidden.run(db, {"ideas": [w["iid"]]})  # safe twice
    assert again["copies"] == 0 and again["ideas"] == 1


def test_bld_c264_the_job_leaves_a_value_the_sharer_shows_and_skips_an_idea_that_is_gone(hdb: Any) -> None:
    db = hdb
    shown_again, elsewhere, gone = (_left_behind(db, shared=False) for _ in range(3))
    show(db, shown_again["iid"], shown_again["hid"], reason="made_up_example", by=shown_again["uid"])
    # The sharer hid one place and still shows the value in another message.
    mid, _ = message(
        db, elsewhere["iid"], elsewhere["uid"],
        f"Folio {made_up()[0]} also belongs to {elsewhere['name']}. It came back again.", seq=2,
    )  # fmt: skip
    other = db.execute(
        "SELECT id FROM hidden_details WHERE idea_uuid = %s AND source_id = %s AND kind = 'name'",
        (elsewhere["iid"], mid),
    ).fetchone()
    show(db, elsewhere["iid"], str(other["id"]), reason="made_up_example", by=elsewhere["uid"])
    db.execute("DELETE FROM ideas WHERE id = %s", (gone["iid"],))

    out = rehidden.run(db, {"ideas": [w["iid"] for w in (shown_again, elsewhere, gone)]})

    assert out["ideas"] == 2 and out["copies"] == 0 and out["still_shown"] == 1
    for w in (shown_again, elsewhere):
        title = db.execute("SELECT title FROM ideas WHERE id = %s", (w["iid"],)).fetchone()["title"]
        assert title == f"Refunds for {w['name']} are late"


def test_bld_c264_the_job_works_when_the_detail_itself_is_gone(hdb: Any) -> None:
    """The message was edited after "Hide it" and no longer has the value in that place, so the audit row's detail is
    gone. The value is still hidden elsewhere on the idea, and the job goes by what is hidden now."""
    db = hdb
    w = _left_behind(db, shared=False)
    message(
        db,
        w["iid"],
        w["uid"],
        f"Folio {made_up()[0]} also belongs to {w['name']}. It came back again.",
        seq=2,
    )
    with db.transaction():  # the edit, as the draft stores it
        edited = hide_message(
            db, w["iid"], "The form came back twice.", by=w["uid"], source_id=w["mid"], gatekeeper=False
        )
        db.execute(
            "UPDATE idea_messages SET text_encrypted = %s WHERE id = %s",
            (seal_text("idea_messages", "text_encrypted", w["mid"], edited.masked), w["mid"]),
        )
    assert count(db, "SELECT count(*) AS n FROM hidden_details WHERE id = %s", w["hid"]) == 0
    assert rehidden.run(db, {"ideas": [w["iid"]]})["copies"] == 2
    assert helpers.tables_containing(db, w["name"]) == []


def test_bld_c264_the_job_reaches_the_stored_previews_hide_this_missed(hdb: Any) -> None:
    db = hdb
    name = made_up_name()
    _, code = person(db)
    _, near_code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True, title=f"Refunds for {name} are late")
    ref = str(db.execute("SELECT idea_id FROM ideas WHERE id = %s", (iid,)).fetchone()["idea_id"])
    near = idea(db, near_code)
    start = len("Refunds for ")
    desk_hide(
        db, iid, source_kind="title", source_id="title", start=start, end=start + len(name), by=reviewer
    )
    preview = {"id": ref, "title": f"Refunds for {name} are late", "in_their_words": "It is late."}
    db.execute(  # what a draft matched before still held afterwards
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
        (near, Jsonb([{"idea": preview, "strength": "close", "reason": "Close match: the same problem"}])),
    )
    assert rehidden.run(db, {"ideas": [iid]})["copies"] == 1
    kept = db.execute("SELECT value FROM idea_parts WHERE idea_uuid = %s", (near,)).fetchone()["value"]
    assert name not in json.dumps(kept, ensure_ascii=False) and kept[0]["idea"]["id"] == ref


def test_bld_c264_the_job_takes_the_extras_out_of_every_stored_list(hdb: Any) -> None:
    """The lists stored before kept the person's own team-up note, unmasked, and the review desk's comparison. They are
    on drafts with no audit row of their own, so the job reads every list."""
    db = hdb
    phone = made_up()[2]
    codes = [person(db)[1] for _ in range(3)]
    old, clean, empty = (idea(db, code) for code in codes)
    preview = {
        "id": "IDEA-000000",
        "title": "Refunds reach the investor late",
        "in_their_words": "It is late.",
    }
    match = {
        "idea": preview,
        "strength": "close",
        "reason": "Close match: the same problem",
        "can_team_up": True,
    }
    extras = {"compare": {"often": "Each week"}, "compare_with": {"id": "IDEA-000001", "often": "Each day"}}
    with_extras = {**match, "idea": {**preview, **extras}, "my_request": {"note": f"Call me on {phone}"}}
    for iid, value in ((old, [match, with_extras]), (clean, [match]), (empty, None)):
        db.execute(
            "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
            (iid, Jsonb(value)),
        )
    assert helpers.tables_containing(db, phone) != []

    out = rehidden.run(db, {"ideas": [old, clean, empty]})

    assert out["lists"] == 1 and out["ideas"] == 0 and out["failed"] == 0
    for iid, value in ((old, [match, match]), (clean, [match]), (empty, None)):
        kept = db.execute("SELECT value FROM idea_parts WHERE idea_uuid = %s", (iid,)).fetchone()["value"]
        assert kept == value
    assert helpers.tables_containing(db, phone) == []
    assert rehidden.run(db, {"ideas": [old, clean, empty]})["lists"] == 0  # safe twice


def test_bld_c264_one_idea_that_fails_does_not_hold_up_the_others_or_count_as_done(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    db = hdb
    caplog.set_level(logging.DEBUG)
    entity = f"job:{rehidden.JOB}:test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(rehidden, "SOME", entity)
    done = "SELECT count(*) AS n FROM audit_log WHERE entity = %s"
    bad, good = sorted((_left_behind(db, shared=False) for _ in range(2)), key=lambda w: w["iid"])
    real = desk.lock_copies

    def breaks(conn: Any, idea_uuid: str) -> None:
        real(conn, idea_uuid)
        if idea_uuid == bad["iid"]:
            conn.execute("SELECT %s::int", (bad["name"],))  # the database's own error text holds the value

    monkeypatch.setattr(desk, "lock_copies", breaks)
    ideas = {"ideas": [bad["iid"], good["iid"]]}
    with pytest.raises(LookupError, match=r"^rehidden_sweep_incomplete$"):
        rehidden.run(db, ideas)
    assert helpers.tables_containing(db, good["name"]) == []
    assert helpers.tables_containing(db, bad["name"]) != []
    assert count(db, done, entity) == 0
    logged = " ".join(str(r.__dict__) for r in caplog.records)
    assert bad["iid"] in logged and "InvalidTextRepresentation" in logged and bad["name"] not in logged

    monkeypatch.setattr(desk, "lock_copies", real)
    assert rehidden.run(db, ideas)["failed"] == 0
    assert helpers.tables_containing(db, bad["name"]) == [] and count(db, done, entity) == 1


# ---- when it runs ------------------------------------------------------------------------------------------


@pytest.fixture
def fresh(hdb: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """No job queued, and an audit name no other test has finished (`audit_log` is append-only). A full run reads no
    idea here: the test database's audit rows name other tests' ideas."""

    def clear() -> None:
        hdb.execute("DELETE FROM jobs WHERE type = %s", (rehidden.JOB,))

    entity = f"job:{rehidden.JOB}:test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(rehidden, "ENTITY", entity)
    monkeypatch.setattr(rehidden, "SOME", f"{entity}:ideas")
    monkeypatch.setattr(rehidden, "_one", lambda *_a, **_k: None)
    monkeypatch.setattr(rehidden, "_lists", lambda *_a, **_k: [], raising=False)
    clear()
    try:
        yield hdb
    finally:
        clear()


def test_bld_c264_the_job_is_queued_until_a_full_run_has_finished(fresh: Any) -> None:
    db = fresh
    assert rehidden.JOB in HANDLERS
    assert rehidden.queue_once(db) is not None
    assert rehidden.queue_once(db) is None  # queued already

    rehidden.run(db, {"ideas": [str(uuid.uuid4())]})  # some ideas only: not a full run
    db.execute("UPDATE jobs SET state = 'done' WHERE type = %s", (rehidden.JOB,))
    assert rehidden.queue_once(db) is not None

    HANDLERS[rehidden.JOB](db, {})
    db.execute("UPDATE jobs SET state = 'done' WHERE type = %s", (rehidden.JOB,))
    assert rehidden.queue_once(db) is None
