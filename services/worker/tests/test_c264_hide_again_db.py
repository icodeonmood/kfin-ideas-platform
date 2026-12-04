""" "Hide it" reaches every copy made while a detail was shown (BLD-C264; L-HIDE.rules/6 and /7, C-HIDDEN.list, DEC-103,
non-negotiable 4).

"Show it" puts a value back in the copy others read, so from then on the assistant, the saved versions, a similar-idea
reason or a colleague's draft can hold it too. "Hide it" used to mask only the text the detail sits in. Here it masks
every other copy as the desk's "Hide this" does, a build or a match still running does not write it back, and a one-time
job puts right the ideas it was pressed on before.

Synthetic values, made up for each test (non-negotiable 11). What each test makes is removed by `hdb`, except
`audit_log`, whose trigger refuses DELETE."""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from core import killswitch
from core.crypto import decrypt_json, encrypt_json
from core.db import connect
from draft import runs, store
from draft.store import Device, Owner
from hide import HideError, desk_hide, hide_again, hide_text, show
from hide import core as hide_core
from hide.core import own_words
from hide.detect import mask
from onepc.context import open_text, seal_text, sealed_context
from similar import index, matching
from similar.preview import Viewer
from similar.views import matches_for
from tests import helpers
from tests.test_hide_store import (
    answer,
    conversation,
    hdb,
    idea,
    made_up,
    made_up_name,
    masked_in,
    masked_message,
    message,
    person,
)

__all__ = ["hdb"]  # the fixture, used by name

pytestmark = pytest.mark.stack

LAPTOP = Device("laptop", "laptop-device-0264")
REASON = "made_up_example"
KINDS = pytest.mark.parametrize("kind", ["name", "phone"])


def _value(kind: str) -> tuple[str, list[str]]:
    """A made-up value, and the ways its copies write it: a name in another case; a number with spaces, hyphens, or
    against a letter, as a quote of the person's words can hold it."""
    if kind == "name":
        name = made_up_name()
        return name, [name, name.lower(), name.upper()]
    phone = made_up()[2]
    return phone, [phone, f"{phone[:5]} {phone[5:]}", f"{phone[:5]}-{phone[5:]}", f"no{phone}"]


def _text(value: str) -> str:
    """The person's words: the value beside a folio, so the rules hide a name there too."""
    return f"Folio {made_up()[0]} belongs to {value}. The form came back twice."


def _detail(db: Any, iid: str, kind: str, source_id: str) -> dict[str, Any]:
    rows = db.execute(
        "SELECT * FROM hidden_details WHERE idea_uuid = %s AND kind = %s AND source_id = %s",
        (iid, kind, source_id),
    ).fetchall()
    assert len(rows) == 1, (kind, source_id, len(rows))
    return dict(rows[0])


def _shown_in_message(db: Any, iid: str, uid: str, value: str, kind: str, seq: int = 1) -> tuple[str, str]:
    """A message with the value, and "Show it" pressed on it. Returns the message's id and the detail's."""
    mid, _ = message(db, iid, uid, _text(value), seq=seq)
    assert value not in masked_message(db, mid)  # hidden until the person shows it
    hid = str(_detail(db, iid, kind, mid)["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    assert value in masked_message(db, mid)
    return mid, hid


def _audits(db: Any, iid: str, action: str = "hide.rehidden") -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in db.execute(
            "SELECT actor, after FROM audit_log WHERE action = %s AND entity = %s ORDER BY id",
            (action, f"idea:{iid}"),
        ).fetchall()
    ]


def _ref(db: Any, iid: str) -> str:
    return str(db.execute("SELECT idea_id FROM ideas WHERE id = %s", (iid,)).fetchone()["idea_id"])


def _left(db: Any, forms: list[str]) -> dict[str, list[str]]:
    """Where a value can still be read in clear, by the form it is written in."""
    found = {f: helpers.tables_containing(db, f) for f in forms}
    return {f: where for f, where in found.items() if where}


# ---- every copy made while it was shown --------------------------------------------------------------------


@KINDS
def test_bld_c264_hide_it_masks_every_copy_made_while_it_was_shown(hdb: Any, kind: str) -> None:
    db = hdb
    value, forms = _value(kind)
    a, b, c, d = (forms * 2)[:4]
    uid, code = person(db)
    reviewer, _ = person(db)
    crew, _ = person(db)
    _, other_code = person(db)
    iid = idea(db, code, shared=True)
    other = idea(db, other_code, shared=True, title="Mandate bounces at capture")
    mid, hid = _shown_in_message(db, iid, uid, value, kind)
    folio_masked = masked_message(db, mid).split(" belongs")[0]

    # What others' copies can hold once it is shown.
    db.execute(
        "UPDATE ideas SET title = %s, summary = %s, often = %s, helper_text = %s, shared_at = now() WHERE id = %s",
        (
            f"Refunds for {a} are late",
            f"{b} waits a week",
            f"Every time {c} calls",
            f"Ask {d} what came",
            iid,
        ),
    )
    db.execute(
        "INSERT INTO idea_fix (idea_uuid, how, needs, solved_note, risks) VALUES (%s, %s, %s, %s, %s)",
        (iid, f"Call {a} back", f"{b} at the branch", f"Not for {c}", f"{d} complains"),
    )
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value, why, source_quote) VALUES "
        "(%s, 'title', 'filled', %s, %s, %s), (%s, 'often', 'filled', %s, %s, %s)",
        (
            iid, Jsonb({"title": f"Refunds for {a} are late", "summary": f"{b} waits a week", "pinned": []}),
            "From your first sentence.", f"belongs to {a}",
            iid, Jsonb(f"Every time {c} calls"), f"From your words: “{d} calls”", f"{d} calls",
        ),
    )  # fmt: skip
    context = sealed_context("idea_versions", "snapshot_encrypted", f"{iid}:1")
    db.execute(
        "INSERT INTO idea_versions (idea_uuid, n, changed_fields, snapshot_encrypted) VALUES (%s, 1, '{title}', %s)",
        (
            iid,
            encrypt_json({"n": 1, "before": {"title": f"{a} waits", "fix": {"how": f"Call {b}"}}}, context),
        ),
    )
    for one, two in ((iid, other), (other, iid)):
        db.execute(
            "INSERT INTO similar_links (idea_uuid, other_idea_uuid, strength, reason) VALUES (%s, %s, 'related', %s)",
            (one, two, f"Related: both mention {a}"),
        )
    db.execute(
        "INSERT INTO draft_runs (idea_uuid, state, receipt, suggestions) VALUES (%s, 'done', %s, %s)",
        (iid, Jsonb([f"Drafted a title: “Refunds for {a} are late”."]), Jsonb([f"Say what {b} was told"])),
    )
    db.execute(
        "UPDATE idea_messages SET text_en_encrypted = %s WHERE id = %s",
        (seal_text("idea_messages", "text_en_encrypted", mid, f"The folio belongs to {a}."), mid),
    )
    qid, aid, _ = answer(db, iid, reviewer, uid, code, "The branch called again")
    db.execute(
        "UPDATE questions SET text_encrypted = %s WHERE id = %s",
        (seal_text("questions", "text_encrypted", qid, f"Is {b} the only one?"), qid),
    )
    eid, _ = conversation(db, iid, crew, "I spoke to the branch today")
    index.sync(db)
    chunk = db.execute(
        "SELECT text, embedding::text AS vec FROM chunks WHERE idea_uuid = %s", (iid,)
    ).fetchone()
    assert _left(db, forms)  # the copies are there to be found
    if kind == "name":
        assert value in chunk["text"]  # a number is always masked in the search copy, a name is not

    out = hide_again(db, iid, hid, by=uid)

    assert out["state"] == "hidden" and "reason" not in out
    index.sync(db)  # the indexer's loop does this every 2 seconds, and every match before it looks
    assert _left(db, forms) == {}
    after = db.execute("SELECT embedding::text AS vec FROM chunks WHERE idea_uuid = %s", (iid,)).fetchone()
    if kind == "name":
        assert after["vec"] != chunk["vec"]
    sealed = [
        masked_message(db, mid),
        open_text(
            "idea_messages", "text_en_encrypted", mid,
            db.execute("SELECT text_en_encrypted AS t FROM idea_messages WHERE id = %s", (mid,)).fetchone()["t"],
        ),
        masked_in(db, "questions", qid),
        str(decrypt_json(bytes(db.execute(
            "SELECT snapshot_encrypted AS s FROM idea_versions WHERE idea_uuid = %s", (iid,)
        ).fetchone()["s"]), context)),
    ]  # fmt: skip
    for copy in sealed:
        assert copy is not None and all(f not in copy for f in forms) and "••••" in copy
    assert masked_message(db, mid).startswith(folio_masked)  # what was hidden before stays hidden
    title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
    assert title == f"Refunds for {mask(kind, value)} are late"
    assert masked_in(db, "answers", aid) == "The branch called again"
    assert masked_in(db, "conversation_entries", eid) == "I spoke to the branch today"

    # The sharer still reads their own words, and their list reads as it did before "Show it": no row per copy.
    assert value in (own_words(db, "message", mid, idea_uuid=iid) or "")
    rows = db.execute(
        "SELECT source, source_id, found_by, state FROM hidden_details WHERE idea_uuid = %s AND kind = %s",
        (iid, kind),
    ).fetchall()
    assert [(r["source"], str(r["source_id"]), r["found_by"], r["state"]) for r in rows] == [
        ("message", mid, "patterns", "hidden")
    ]
    # Audited with IDs and counts only.
    (row,) = _audits(db, iid)
    assert row["actor"] == f"user:{uid}" and row["after"]["hidden_id"] == hid and row["after"]["kind"] == kind
    assert row["after"]["other_copies"] >= 10
    assert all(f not in json.dumps(row["after"], ensure_ascii=False) for f in forms)

    # "Show it" is still the person's, and still needs one of the three reasons.
    with pytest.raises(HideError) as missing:
        show(db, iid, hid, reason="because", by=uid)
    assert missing.value.code == "reason_required"
    show(db, iid, hid, reason=REASON, by=uid)
    assert value in masked_message(db, mid)


@KINDS
def test_bld_c264_a_text_someone_else_typed_with_the_value_hides_too(hdb: Any, kind: str) -> None:
    """A copy with its typer's own words is rebuilt from them, so it gets a detail of its own, as the desk's sweep
    gives it. Nobody had hidden or shown it there. A number typed there is hidden as it is typed, so only a name
    typed alone needs the sweep."""
    db = hdb
    value, _ = _value(kind)
    uid, code = person(db)
    reviewer, _ = person(db)
    crew, _ = person(db)
    iid = idea(db, code, shared=True)
    _, hid = _shown_in_message(db, iid, uid, value, kind)
    _, aid, _ = answer(db, iid, reviewer, uid, code, f"Only {value} so far")
    said = f"I spoke to {value} today"
    eid, _ = conversation(db, iid, crew, said)
    assert (value in masked_in(db, "conversation_entries", eid)) is (kind == "name")

    hide_again(db, iid, hid, by=uid)

    assert value not in masked_in(db, "answers", aid)
    assert value not in masked_in(db, "conversation_entries", eid)
    assert own_words(db, "conversation", eid, idea_uuid=iid) == said  # its author reads their own words
    assert _detail(db, iid, kind, eid)["found_by"] == "patterns"  # not the desk's: the author may show it


# ---- the same value shown in more than one place -----------------------------------------------------------


@KINDS
def test_bld_c264_the_persons_other_shown_places_of_the_value_hide_with_it(hdb: Any, kind: str) -> None:
    """Lane E for the lead, 4 Dec: both hide, each with its own audit row; another person's shown detail is theirs."""
    db = hdb
    value, forms = _value(kind)
    # The same value typed another way, which the rules find too (they need a name's capitals).
    again = f"{value[:5]} {value[5:]}" if kind == "phone" else value.replace(" ", "  ")
    uid, code = person(db)
    crew, _ = person(db)
    iid = idea(db, code, shared=True)
    first, hid = _shown_in_message(db, iid, uid, value, kind)
    second, also = _shown_in_message(db, iid, uid, again, kind, seq=2)
    eid, _ = conversation(db, iid, crew, _text(value))
    theirs = str(_detail(db, iid, kind, eid)["id"])
    show(db, iid, theirs, reason=REASON, by=crew)

    hide_again(db, iid, hid, by=uid)

    assert value not in masked_message(db, first) and again not in masked_message(db, second)
    assert {r["after"]["hidden_id"] for r in _audits(db, iid)} == {hid, also}
    assert len(_audits(db, iid)) == 2
    mine = [_detail(db, iid, kind, m) for m in (first, second)]
    assert [(m["state"], m["reason"], m["found_by"]) for m in mine] == [("hidden", None, "patterns")] * 2
    assert value in masked_in(db, "conversation_entries", eid)  # the crew member's own choice stands
    kept = _detail(db, iid, kind, eid)
    assert (kept["state"], kept["reason"]) == ("shown", REASON)
    assert _left(db, forms) == {}

    show(db, iid, also, reason=REASON, by=uid)  # each can be shown again by itself
    assert again in masked_message(db, second) and value not in masked_message(db, first)


def test_bld_c264_one_number_found_as_two_kinds_hides_in_both_places(hdb: Any) -> None:
    """The vault's tag carries the type, so a number found as a folio in one message and as an account number in
    another has two tags. The value is the same one to the person."""
    db = hdb
    number = f"41{secrets.randbelow(90_000_000) + 10_000_000}"
    uid, code = person(db)
    iid = idea(db, code)
    mids, hids = [], []
    for seq, (kind, text) in enumerate(
        (
            ("folio", f"Folio {number} came back twice."),
            ("account", f"The bank account number {number} is closed."),
        ),
        start=1,
    ):
        mid, _ = message(db, iid, uid, text, seq=seq)
        hids.append(str(_detail(db, iid, kind, mid)["id"]))  # the case this test is about
        mids.append(mid)
        show(db, iid, hids[-1], reason=REASON, by=uid)

    hide_again(db, iid, hids[0], by=uid)

    assert all(number not in masked_message(db, m) for m in mids)
    assert {r["after"]["hidden_id"] for r in _audits(db, iid)} == set(hids)


def test_bld_c264_a_crew_members_hide_it_leaves_what_the_sharer_still_shows(hdb: Any) -> None:
    """The title and the parts were made from the sharer's words, so the sharer's choice governs them."""
    db = hdb
    value, _ = _value("name")
    uid, code = person(db)
    crew, _ = person(db)
    iid = idea(db, code, shared=True, title=f"Refunds for {value} are late")
    mid, hid = _shown_in_message(db, iid, uid, value, "name")
    eid, _ = conversation(db, iid, crew, _text(value))
    theirs = str(_detail(db, iid, "name", eid)["id"])
    show(db, iid, theirs, reason=REASON, by=crew)

    hide_again(db, iid, theirs, by=crew)

    assert value not in masked_in(db, "conversation_entries", eid)
    assert value in masked_message(db, mid)
    assert db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"] == (
        f"Refunds for {value} are late"
    )
    assert str(_detail(db, iid, "name", mid)["state"]) == "shown"

    hide_again(db, iid, hid, by=uid)  # and then the sharer's own
    assert _left(db, [value]) == {}


def test_bld_c264_the_desks_hide_still_wins(hdb: Any) -> None:
    db = hdb
    value, _ = _value("name")
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True, title=f"Refunds for {value} are late")
    mid, hid = _shown_in_message(db, iid, uid, value, "name")
    seen = masked_message(db, mid)
    at = seen.index(value)
    desk_hide(db, iid, source_kind="message", source_id=mid, start=at, end=at + len(value), by=reviewer)
    with pytest.raises(HideError) as refused:
        hide_again(db, iid, hid, by=uid)
    assert (refused.value.status, refused.value.code) == (403, "forbidden")
    with pytest.raises(HideError) as refused:
        show(db, iid, hid, reason=REASON, by=uid)
    assert (refused.value.status, refused.value.code) == (403, "forbidden")
    assert _left(db, [value]) == {} and _audits(db, iid) == []


# ---- text typed by hand, with the assistant off (DEC-105) --------------------------------------------------


def test_bld_c264_text_typed_by_hand_with_the_assistant_off_is_masked_too(hdb: Any) -> None:
    db = hdb
    db.execute("UPDATE kill_switches SET state = 'off' WHERE name = 'ai.all'")
    killswitch.clear_cache()
    name, phone = made_up_name(), made_up()[2]
    uid, code = person(db)
    owner = Owner(uid, code)
    iid, _ = store.create(db, owner, LAPTOP, text=f"{_text(name)} {_text(phone)}")
    mid = str(db.execute("SELECT id FROM idea_messages WHERE idea_uuid = %s", (iid,)).fetchone()["id"])
    name_id = str(_detail(db, iid, "name", mid)["id"])
    show(db, iid, name_id, reason=REASON, by=uid)
    # A name typed alone is not found by the rules; a number is, until the person shows it and saves again.
    store.set_part(db, owner, iid, "title", LAPTOP, {"value": f"{name} waits for a refund"})
    summary = {"value": f"The branch rings {phone} each week"}
    store.set_part(db, owner, iid, "summary", LAPTOP, summary)
    edit = str(_detail(db, iid, "phone", f"{iid}:part:summary:0")["id"])
    show(db, iid, edit, reason=REASON, by=uid)
    store.set_part(db, owner, iid, "summary", LAPTOP, summary)
    part = db.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'title'", (iid,)
    ).fetchone()
    assert name in part["value"]["title"] and phone in part["value"]["summary"]

    hide_again(db, iid, name_id, by=uid)
    part = db.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'title'", (iid,)
    ).fetchone()
    assert part["value"]["title"] == f"{mask('name', name)} waits for a refund"
    assert phone in part["value"]["summary"]  # another value, still shown
    hide_again(db, iid, edit, by=uid)  # a detail in the hand-typed text itself

    assert _left(db, [name, phone]) == {}
    assert db.execute("SELECT count(*) AS n FROM llm_calls").fetchone()["n"] == 0


# ---- a build still running ---------------------------------------------------------------------------------


@pytest.fixture
def second(hdb: Any, test_database: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """Another connection to the same database: the person's own request while a build runs on its own."""
    url = helpers.db_url(test_database)
    monkeypatch.setattr(runs, "_open", lambda: connect(url, autocommit=True))
    runs._means_cache.update(at=0.0, means=None)
    conn = connect(url, autocommit=True)
    try:
        yield conn
    finally:
        conn.close()


def _answers(value: str, before_answering: Callable[[], None]) -> Any:
    """Stands in for the gateway: what the model was asked for holds the shown value, and the person presses a button
    before any part has its answer."""
    once = threading.Lock()
    done: list[bool] = []

    def run_agent(_agent: str, inputs: dict[str, Any], _scope: str, *, conn: Any) -> Any:
        with once:
            if not done:
                before_answering()
                done.append(True)
        blank: dict[str, Any] = {
            "title": None,
            "summary": None,
            "often": None,
            "who": [],
            "worth": [],
            "area": None,
        }
        answers: dict[str, dict[str, Any]] = {
            "title": {"title": f"Refunds for {value} are late", "summary": f"The branch rings {value}."},
            "often": {"often": f"Each time {value} calls"},
            "who": {"who": ["Investors"], "reason": f"because {value} is an investor"},
        }
        part = answers.get(str(inputs["part"]), {})
        evidence = [f"belongs to {value}"] if part else []
        return SimpleNamespace(data={**blank, "reason": None, "evidence": evidence, **part}, dropped=[])

    return run_agent


def _draft_with_shown(db: Any, kind: str) -> tuple[str, str, str, str, str]:
    """An open draft whose only message shows the value, and a build of it begun: (idea, uid, detail, value, run)."""
    value, _ = _value(kind)
    uid, code = person(db)
    iid = idea(db, code, title="")
    mid, hid = _shown_in_message(db, iid, uid, value, kind)
    db.execute("UPDATE ideas SET char_count = 200 WHERE id = %s", (iid,))  # enough words for every part
    with db.transaction():
        run_id = runs.begin(db, iid, trigger="edit", message_id=mid, new_text=masked_message(db, mid))
    assert run_id is not None
    return iid, uid, hid, value, run_id


def _built(db: Any, iid: str) -> dict[str, dict[str, Any]]:
    return {
        str(r["key"]): dict(r)
        for r in db.execute(
            "SELECT key, state, value, why, source_quote FROM idea_parts WHERE idea_uuid = %s", (iid,)
        ).fetchall()
    }


@KINDS
@pytest.mark.parametrize("pressed", [True, False])
def test_bld_c264_a_build_running_when_hide_it_is_pressed_does_not_write_the_value_back(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch, kind: str, pressed: bool
) -> None:
    db = hdb
    iid, uid, hid, value, run_id = _draft_with_shown(db, kind)

    def press() -> None:
        if pressed:
            hide_again(second, iid, hid, by=uid)

    monkeypatch.setattr(runs, "run_agent", _answers(value, press))
    runs.execute(run_id)

    built = _built(db, iid)
    assert built["title"]["state"] == "filled" and built["often"]["state"] == "filled"
    receipt = db.execute("SELECT state, receipt FROM draft_runs WHERE id = %s", (run_id,)).fetchone()
    assert receipt["state"] == "done" and any("Drafted a title" in line for line in receipt["receipt"])
    if not pressed:  # a value the person still shows is written as they chose
        assert value in built["title"]["value"]["title"] and value in built["often"]["value"]
        return
    assert built["title"]["value"]["title"] == f"Refunds for {mask(kind, value)} are late"
    assert built["who"]["value"] == ["Investors"]  # labels from our own list are never rewritten
    assert _left(db, [value]) == {}


def test_bld_c264_a_build_waits_for_a_hide_it_that_has_not_finished(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The write takes hide's lock before it reads what is hidden, so it sees a "Hide it" that was still open."""
    db = hdb
    iid, uid, hid, value, run_id = _draft_with_shown(db, "name")
    answered = threading.Event()
    monkeypatch.setattr(runs, "run_agent", _answers(value, answered.set))
    with second.transaction():
        hide_again(second, iid, hid, by=uid)
        build = threading.Thread(target=runs.execute, args=(run_id,))
        build.start()
        assert answered.wait(10)
        time.sleep(0.5)  # long enough for a write that does not wait
    build.join(30)
    assert not build.is_alive()
    assert _built(db, iid)["title"]["state"] == "filled"
    assert _left(db, [value]) == {}


def test_bld_c264_a_title_the_person_typed_is_not_written_back_as_it_was(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The title is the person's and the summary is being built: the build writes both, and it read the title before
    "Hide it" masked it."""
    db = hdb
    iid, uid, hid, value, run_id = _draft_with_shown(db, "name")
    db.execute(
        "UPDATE idea_parts SET value = %s WHERE idea_uuid = %s AND key = 'title'",
        (Jsonb({"title": f"{value} waits for a refund", "summary": None, "pinned": ["title"]}), iid),
    )
    real = runs.result_of

    def result_of(key: str, *args: Any) -> Any:
        out = real(key, *args)  # the person's title is in hand by now
        if key == "title":
            hide_again(second, iid, hid, by=uid)
        return out

    monkeypatch.setattr(runs, "run_agent", _answers(value, lambda: None))
    monkeypatch.setattr(runs, "result_of", result_of)
    runs.execute(run_id)

    title = _built(db, iid)["title"]["value"]
    assert title["title"] == f"{mask('name', value)} waits for a refund" and title["pinned"] == ["title"]
    assert _left(db, [value]) == {}


def test_bld_c264_a_receipt_written_as_hide_it_is_pressed_does_not_keep_the_value(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The receipt quotes the title. "Hide it" comes between reading the title and storing the receipt."""
    db = hdb
    iid, uid, hid, value, run_id = _draft_with_shown(db, "name")
    db.execute(
        "UPDATE idea_parts SET state = 'filled', value = %s WHERE idea_uuid = %s AND key = 'title'",
        (Jsonb({"title": f"Refunds for {value} are late", "summary": None, "pinned": []}), iid),
    )
    press = threading.Thread(target=hide_again, args=(second, iid, hid), kwargs={"by": uid})
    real = runs.parts.receipt

    def receipt(*args: Any, **kwargs: Any) -> list[str]:
        lines = real(*args, **kwargs)
        assert any(value in line for line in lines)
        press.start()
        press.join(1)  # it finishes here, or waits for this write
        return lines

    monkeypatch.setattr(runs.parts, "receipt", receipt)
    runs.finish(db, run_id, before={})
    press.join(30)
    assert not press.is_alive()
    stored = db.execute("SELECT receipt FROM draft_runs WHERE id = %s", (run_id,)).fetchone()["receipt"]
    assert any("Drafted a title" in line for line in stored)
    assert _left(db, [value]) == {}


# ---- similar ideas: the reason, and the preview a colleague's draft keeps -----------------------------------


def _pair(db: Any, value: str) -> dict[str, str]:
    """Ravi's shared idea with the name in its title, shown; and a colleague's draft about the same thing."""
    uid, code = person(db)
    near_uid, near_code = person(db)
    iid = idea(db, code, shared=True, title=f"Refunds for {value} are late")
    db.execute("UPDATE ideas SET shared_at = now() WHERE id = %s", (iid,))
    near = idea(db, near_code, title="Refunds reach the investor late")
    _, hid = _shown_in_message(db, iid, uid, value, "name")
    return {
        "iid": iid, "uid": uid, "hid": hid, "near": near, "ref": _ref(db, iid),
        "near_uid": near_uid, "near_code": near_code,
    }  # fmt: skip


def _listed(db: Any, near: str) -> Any:
    return db.execute(
        "SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = 'similar'", (near,)
    ).fetchone()["value"]


def _press(db: Any, p: dict[str, str], by: str, value: str) -> None:
    """ "Hide it" by the sharer, or "Hide this" by a reviewer on the idea's title."""
    if by == "hide_it":
        hide_again(db, p["iid"], p["hid"], by=p["uid"])
        return
    reviewer, _ = person(db)
    start = len("Refunds for ")
    desk_hide(
        db, p["iid"], source_kind="title", source_id="title", start=start, end=start + len(value), by=reviewer
    )


def _preview(ref: str, value: str, **more: Any) -> dict[str, Any]:
    idea_ = {
        "id": ref,
        "title": f"Refunds for {value} are late",
        "in_their_words": f"{value} waits a week.",
        **more,
    }
    return {"idea": idea_, "strength": "close", "reason": f"Close match: {value}"}


def _keep_list(db: Any, near: str, matches: list[dict[str, Any]]) -> None:
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
        (near, Jsonb(matches)),
    )


BY = pytest.mark.parametrize("by", ["hide_it", "the_desk"])


@BY
def test_bld_c264_the_preview_a_colleagues_draft_keeps_is_masked_too(hdb: Any, by: str) -> None:
    """A draft stores the similar ideas found for it: their title, a sentence, what they look for and why they match.
    "Hide this" missed that copy as "Hide it" did."""
    db = hdb
    value, _ = _value("name")
    p = _pair(db, value)
    lead = {"id": "p1", "name": value, "first_name": value.split()[0], "initials": "KR"}
    match = _preview(p["ref"], value, looking_for=f"Someone who knows {value}", lead=lead, crew_faces=[lead])
    another = _preview("IDEA-000000", value)
    _keep_list(db, p["near"], [match, another])
    # The list stays with an idea after Send, so every stored one counts, not only a draft's.
    _, sent_code = person(db)
    sent = idea(db, sent_code, shared=True)
    _keep_list(db, sent, [_preview(p["ref"], value)])

    _press(db, p, by, value)

    assert value not in json.dumps(_listed(db, sent), ensure_ascii=False)
    first, untouched = _listed(db, p["near"])
    masked = mask("name", value)
    assert first["idea"]["title"] == f"Refunds for {masked} are late"
    assert first["idea"]["in_their_words"] == f"{masked} waits a week."
    assert first["idea"]["looking_for"] == f"Someone who knows {masked}"
    assert first["reason"] == f"Close match: {masked}"
    assert first["idea"]["lead"] == lead and first["idea"]["crew_faces"] == [
        lead
    ]  # colleagues' names are not hidden
    assert untouched == another  # another idea's preview is not this idea's to change


def _similar_run(db: Any, near: str) -> str:
    """A running build of the draft's similar ideas alone."""
    run_id = str(uuid.uuid4())
    db.execute(
        "INSERT INTO draft_runs (id, idea_uuid, state, parts) VALUES (%s, %s, 'running', '{similar}')",
        (run_id, near),
    )
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, run_id) VALUES (%s, 'similar', 'updating', %s)",
        (near, run_id),
    )
    return run_id


@BY
def test_bld_c264_a_match_running_when_the_value_is_hidden_keeps_no_old_preview(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch, by: str
) -> None:
    db = hdb
    value, _ = _value("name")
    p = _pair(db, value)
    run_id = _similar_run(db, p["near"])

    def similar_for(*_a: Any) -> list[dict[str, Any]]:
        _press(second, p, by, value)  # the preview was read before it
        return [_preview(p["ref"], value)]

    monkeypatch.setattr(runs.adapters, "similar_for", similar_for)
    runs.execute(run_id)

    (kept,) = _listed(db, p["near"])
    assert kept["idea"]["id"] == p["ref"] and kept["strength"] == "close"
    assert value not in json.dumps(kept, ensure_ascii=False)
    assert kept["idea"]["title"] == f"Refunds for {mask('name', value)} are late"


def test_bld_c264_a_hide_still_open_when_the_list_is_stored_is_caught_and_holds_up_only_its_own_idea(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lane A's read: the other idea's hide lock can be held for seconds (its check after Send asks the judge under it).
    The build waits for it holding no lock of its own, so the draft's owner can go on saving."""
    db = hdb
    value, _ = _value("name")
    p = _pair(db, value)
    run_id = _similar_run(db, p["near"])
    monkeypatch.setattr(runs.adapters, "similar_for", lambda *_a: [_preview(p["ref"], value)])
    with second.transaction():
        hide_again(
            second, p["iid"], p["hid"], by=p["uid"]
        )  # it swept before the list was stored, and is still open
        build = threading.Thread(target=runs.execute, args=(run_id,))
        build.start()
        for _ in range(100):
            if _listed(db, p["near"]) is not None:
                break
            time.sleep(0.05)
        assert _listed(db, p["near"]) is not None
        db.execute("SET lock_timeout = '2s'")
        try:
            with db.transaction():  # what saving a message in the draft takes first
                hide_core.lock(db, p["near"])
                db.execute("SELECT 1 FROM ideas WHERE id = %s FOR UPDATE", (p["near"],))
        finally:
            db.execute("RESET lock_timeout")
    build.join(30)
    assert not build.is_alive()
    assert value not in json.dumps(_listed(db, p["near"]), ensure_ascii=False)


def test_bld_c264_two_ideas_hidden_at_once_both_reach_the_same_stored_lists(hdb: Any, second: Any) -> None:
    db = hdb
    one, two = _value("name")[0], _value("name")[0]
    p, q = _pair(db, one), _pair(db, two)
    lists = [p["near"], q["near"]]
    for near in lists:
        _keep_list(db, near, [_preview(p["ref"], one), _preview(q["ref"], two)])
    other = threading.Thread(target=hide_again, args=(second, q["iid"], q["hid"]), kwargs={"by": q["uid"]})
    with db.transaction():
        hide_again(db, p["iid"], p["hid"], by=p["uid"])
        other.start()
        other.join(0.5)  # it waits for the rows, or has finished
    other.join(30)
    assert not other.is_alive()
    for near in lists:
        kept = json.dumps(_listed(db, near), ensure_ascii=False)
        assert one not in kept and two not in kept


def _labelled(p: dict[str, str], value: str, then: Callable[[], None]) -> Any:
    """Stands in for the judge: it names the value it read in the other idea's title, and `then` happens meanwhile."""

    def label(*_a: Any, **_k: Any) -> Any:
        then()
        return [matching.Found(p["iid"], "related", f"Related: both mention {value}", 0.9)], "judge"

    return label


def _reason(db: Any, p: dict[str, str]) -> str:
    row = db.execute(
        "SELECT reason FROM similar_links WHERE idea_uuid = %s AND other_idea_uuid = %s",
        (p["near"], p["iid"]),
    ).fetchone()
    return str(row["reason"])


def test_bld_c264_a_reason_written_after_hide_it_does_not_name_the_value(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = hdb
    value, _ = _value("name")
    p = _pair(db, value)

    def press() -> None:
        hide_again(second, p["iid"], p["hid"], by=p["uid"])

    monkeypatch.setattr(matching, "label", _labelled(p, value, press))
    assert matching.match_idea(db, p["near"], force=True).state == "done"
    assert _reason(db, p) == f"Related: both mention {mask('name', value)}"


@pytest.mark.parametrize("held", ["iid", "near"])
def test_bld_c264_a_match_never_waits_for_hides_lock(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch, held: str
) -> None:
    """A match holds rows of the search index by the time it saves, and the check after Send takes hide's lock and then
    those rows: waiting here would end one of them. With the lock busy, on either idea, the plain line is kept."""
    db = hdb
    value, _ = _value("name")
    p = _pair(db, value)
    monkeypatch.setattr(matching, "label", _labelled(p, value, lambda: None))
    db.execute("SET lock_timeout = '3s'")
    try:
        with second.transaction():
            hide_core.lock(second, p[held])
            assert matching.match_idea(db, p["near"], force=True).state == "done"
    finally:
        db.execute("RESET lock_timeout")
    assert _reason(db, p) == "Related: a similar problem"


@pytest.mark.usefixtures("second")  # the build opens its own connections: to this database
def test_bld_c264_a_draft_keeps_no_note_and_no_comparison_in_its_similar_list(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lane A's read: the stored list also held the person's own team-up note to that idea, unmasked, and for someone on
    the review desk the other idea's "how often" in its sharer's words. No screen reads either from the draft."""
    db = hdb
    value, _ = _value("name")
    phone = made_up()[2]
    p = _pair(db, value)
    db.execute("UPDATE ideas SET often = %s WHERE id = %s", (f"Each time {value} calls", p["iid"]))
    db.execute("INSERT INTO role_grants (user_id, role) VALUES (%s, 'reviewer')", (p["near_uid"],))
    rid = str(uuid.uuid4())
    note = f"Call me on {phone} and I will help."
    masked, hidden = hide_text(db, p["iid"], note, by=p["near_uid"], source="teamup", source_id=rid)
    assert hidden == 1 and phone not in masked
    db.execute(
        "INSERT INTO teamup_requests (id, idea_uuid, from_code, note_encrypted, state, sent_at) "
        "VALUES (%s, %s, %s, %s, 'sent', now())",
        (rid, p["iid"], p["near_code"], seal_text("teamup_requests", "note_encrypted", rid, masked)),
    )
    monkeypatch.setattr(matching, "label", _labelled(p, value, lambda: None))

    runs.execute(_similar_run(db, p["near"]))

    (kept,) = _listed(db, p["near"])
    assert kept["idea"]["id"] == p["ref"] and kept["idea"]["title"] == f"Refunds for {value} are late"
    assert set(kept) == {"idea", "strength", "reason", "can_team_up", "team_up_why_not"}
    assert not {"compare", "compare_with"} & set(kept["idea"])
    assert _left(db, [phone]) == {}
    # Check it and the review desk ask for their own list, and still get both.
    (asked,) = matches_for(db, p["near"], Viewer.of(db, p["near_uid"])) or []
    assert asked["my_request"]["note"] == note and value in str(asked["idea"]["compare"])


@pytest.mark.usefixtures("second")
def test_bld_c264_a_part_that_breaks_is_in_the_log_without_its_words(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    db = hdb
    caplog.set_level(logging.DEBUG)
    value, _ = _value("name")
    run_id = _similar_run(db, _pair(db, value)["near"])

    def breaks(*_a: Any) -> None:
        raise RuntimeError(value)

    monkeypatch.setattr(runs, "_run_part", breaks)
    runs.execute(run_id)
    broke = [str(r.__dict__) for r in caplog.records if "draft.part_error" in str(r.__dict__)]
    assert len(broke) == 1 and run_id in broke[0] and "RuntimeError" in broke[0]
    assert all(value not in str(r.__dict__) for r in caplog.records)
