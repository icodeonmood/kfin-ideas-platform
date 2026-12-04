"""Lane A's read of BLD-C264: the one-time job on ideas as the builds on the server left them (lane E, 4 Dec).

A mix on one database, not one clean case at a time: names the pass hid, words the name rules took for a customer's by
mistake, a desk hide, "Hide it" as it was before BLD-C264, on a sent idea and on a draft, and colleagues' drafts that
keep previews of them. Every text others can read is taken before and after the job and compared, so anything the job
changes that nobody chose to hide shows up, wherever it is. Synthetic values only. Throwaway branch, never merged."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from core.crypto import decrypt_json, encrypt_json
from draft import runs
from hide import backfill, desk, desk_hide, rehidden, show
from hide import core as hide_core
from hide import detect as hide_detect
from hide.core import details_for
from onepc.context import open_text, seal_text, sealed_context
from teamup import adapters
from tests.test_c264_hide_again_db import _answers, second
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

pytestmark = pytest.mark.stack

__all__ = ["hdb", "second"]  # the fixtures, used by name

# For r9's IT pack: how many ideas and stored lists the job will look at, and why. Counts only.
COUNT_FOR_JOB = """
WITH acted AS (
  SELECT i.id, bool_or(a.action = 'hide.rehidden') AS again, bool_or(a.action = 'hide.desk_hidden') AS desk
  FROM audit_log a JOIN ideas i ON a.entity = 'idea:' || i.id::text
  WHERE a.action IN ('hide.rehidden', 'hide.desk_hidden') GROUP BY i.id
), kept AS (
  SELECT p.idea_uuid, m FROM idea_parts p CROSS JOIN LATERAL jsonb_array_elements(
    CASE WHEN jsonb_typeof(p.value) = 'array' THEN p.value ELSE '[]'::jsonb END) m WHERE p.key = 'similar'
), previewed AS (
  SELECT DISTINCT i.id FROM kept JOIN ideas i ON i.idea_id = kept.m->'idea'->>'id'
  WHERE EXISTS (SELECT 1 FROM hidden_details d
                WHERE d.idea_uuid = i.id AND d.state = 'hidden' AND d.vault_tag IS NOT NULL)
)
SELECT (SELECT count(*) FROM acted WHERE again) AS ideas_hidden_again,
       (SELECT count(*) FROM acted WHERE desk) AS ideas_desk_hidden,
       (SELECT count(*) FROM previewed) AS ideas_in_a_list,
       (SELECT count(*) FROM (SELECT id FROM acted UNION SELECT id FROM previewed) x) AS ideas_in_all,
       (SELECT count(DISTINCT idea_uuid) FROM kept
        WHERE m ? 'my_request' OR m->'idea' ?| ARRAY['compare', 'compare_with']) AS lists_to_clean
"""
WRONG = "Aditya Birla"  # an AMC's name: beside a folio the name rules take it for a customer's
CODE = "R07"  # a rejection code, the same way


def _texts(db: Any, iid: str) -> dict[str, str]:
    """Every text of one idea that someone other than its typer can read, the sealed ones opened."""
    out: dict[str, str] = {}

    def add(key: str, value: object) -> None:
        if value is not None:
            out[key] = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    for table, key, columns in (
        ("ideas", "id", ("title", "summary", "often", "helper_text")),
        ("idea_fix", "idea_uuid", ("how", "needs", "solved_note", "risks")),
    ):
        row = db.execute(f"SELECT * FROM {table} WHERE {key} = %s", (iid,)).fetchone()  # noqa: S608
        for c in columns if row else ():
            add(f"{table}.{c}", row[c])
    for p in db.execute("SELECT * FROM idea_parts WHERE idea_uuid = %s", (iid,)).fetchall():
        for c in ("value", "why", "source_quote"):
            add(f"part.{p['key']}.{c}", p[c])
    for n, r in enumerate(
        db.execute("SELECT * FROM draft_runs WHERE idea_uuid = %s ORDER BY id", (iid,)).fetchall()
    ):
        add(f"run{n}.receipt", r["receipt"])
        add(f"run{n}.suggestions", r["suggestions"])
    for m in db.execute("SELECT id, seq FROM idea_messages WHERE idea_uuid = %s", (iid,)).fetchall():
        add(f"message{m['seq']}", masked_message(db, str(m["id"])))
    for v in db.execute("SELECT * FROM idea_versions WHERE idea_uuid = %s", (iid,)).fetchall():
        context = sealed_context("idea_versions", "snapshot_encrypted", f"{iid}:{v['n']}")
        add(f"version{v['n']}", decrypt_json(bytes(v["snapshot_encrypted"]), context))
    for r in db.execute(
        "SELECT id, note_encrypted FROM merge_requests WHERE draft_uuid = %s", (iid,)
    ).fetchall():
        add("ask", open_text("merge_requests", "note_encrypted", str(r["id"]), r["note_encrypted"]))
    return out


def _details(db: Any, iid: str) -> list[tuple[Any, ...]]:
    rows = db.execute(
        "SELECT id, source, source_id, kind, state, found_by FROM hidden_details WHERE idea_uuid = %s ORDER BY id",
        (iid,),
    ).fetchall()
    return [tuple(str(x) for x in r.values()) for r in rows]


def _copies(db: Any, iid: str, words: str) -> None:
    """What a build, "My fix" and an edit made from the idea while `words` could be read: a summary, a part, a fix, a
    receipt and a saved version."""
    db.execute("UPDATE ideas SET summary = %s WHERE id = %s", (f"{words} wait a week", iid))
    db.execute("INSERT INTO idea_fix (idea_uuid, how) VALUES (%s, %s)", (iid, f"Call back about {words}"))
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value, source_quote) VALUES (%s, 'often', 'filled', %s, %s)",
        (iid, Jsonb(f"Each month for {words}"), f"it was for {words}"),
    )
    db.execute(
        "INSERT INTO draft_runs (idea_uuid, state, receipt, suggestions) VALUES (%s, 'done', %s, '[]')",
        (iid, Jsonb([f"Drafted a title: “{words} wait”."])),
    )
    context = sealed_context("idea_versions", "snapshot_encrypted", f"{iid}:1")
    db.execute(
        "INSERT INTO idea_versions (idea_uuid, n, changed_fields, snapshot_encrypted) VALUES (%s, 1, '{title}', %s)",
        (iid, encrypt_json({"n": 1, "before": {"title": f"{words} wait"}}, context)),
    )


def _old_hide_it(db: Any, iid: str, uid: str, mid: str, kind: str) -> None:
    """ "Show it", and "Hide it" as it was before BLD-C264: the detail, its own text and the audit row."""
    hid = next(str(d["id"]) for d in details_for(db, iid, "message", mid) if d["kind"] == kind)
    show(db, iid, hid, reason="made_up_example", by=uid)
    with db.transaction():
        hide_core.lock(db, iid)
        row = dict(db.execute("SELECT * FROM hidden_details WHERE id = %s", (hid,)).fetchone())
        new = desk._rehide(db, row)
        desk._rewrite(db, iid, new, lambda: details_for(db, iid, "message", mid))
        hide_core.audit(db, uid, "hide.rehidden", iid, {"hidden_id": hid, "kind": new["kind"]})


def _read(match: dict[str, Any]) -> tuple[str, str, str]:
    return match["idea"]["title"], match["idea"]["in_their_words"], match["reason"]


def _ask(db: Any, iid: str, uid: str, code: str, other: str, words: str) -> None:
    """What "Ask {lead} to merge mine in" stores for a draft (`teamup.drafts.ask`), the gatekeeper finding nothing."""
    rid = str(uuid.uuid4())
    with db.transaction():
        hide_core.lock(db, iid)
        masked, _ = adapters.hide(
            db, iid, words, by=uid, source_id=adapters.ask_id(rid), gate=hide_detect.Gate([])
        )
        db.execute(
            "INSERT INTO merge_requests (id, draft_uuid, other_idea_uuid, from_code, note_encrypted) "
            "VALUES (%s, %s, %s, %s, %s)",
            (rid, iid, other, code, seal_text("merge_requests", "note_encrypted", rid, masked)),
        )


def _previews(db: Any, near: str, ideas: dict[str, str]) -> None:
    """The list a colleague's draft kept: each idea as it read then (`ideas`: id -> its title at that moment)."""
    kept = []
    for iid, title in ideas.items():
        ref = db.execute("SELECT idea_id FROM ideas WHERE id = %s", (iid,)).fetchone()["idea_id"]
        shown = {"id": str(ref), "title": title, "in_their_words": f"So it was: {title}."}
        kept.append({"idea": shown, "strength": "close", "reason": f"Both say: {title}"})
    kept[0]["my_request"] = {"note": "Their own team-up note, as a list kept it before BLD-C264"}
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
        (near, Jsonb(kept)),
    )


def test_lane_a_the_job_on_ideas_as_the_older_builds_left_them(
    hdb: Any, second: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    db = hdb
    caplog.set_level(logging.DEBUG)
    counted = db.execute(COUNT_FOR_JOB).fetchone()
    reviewer, _ = person(db)
    titles: dict[str, str] = {}  # each sent idea's title as a colleague's draft kept it
    acted: dict[str, list[tuple[str, str]]] = {}  # idea -> (kind, value) someone chose to hide
    names: dict[str, str] = {}  # what each idea is here for, for the messages

    def made(what: str, title: str, *, shared: bool = True) -> tuple[str, str]:
        uid, code = person(db)
        iid = idea(db, code, shared=shared, title=title)
        names[iid], acted[iid] = what, []
        if shared:
            titles[iid] = title
        return uid, iid

    # 1. Nobody did anything on it.
    uid, iid = made("untouched", f"{WRONG} statements come late")
    message(db, iid, uid, f"Folio 12345678 {WRONG} came back.")
    _copies(db, iid, WRONG)

    # 2. The rules took an AMC for a customer; the sharer showed a phone number and hid it again.
    uid, iid = made("wrong name, phone hidden again", f"{WRONG} letters come late")
    message(db, iid, uid, f"Folio 12345678 {WRONG} came back.")
    phone = made_up()[2]
    mid, _ = message(db, iid, uid, f"Call {phone} after 6.", seq=2)
    _copies(db, iid, f"{WRONG} and {phone}")
    _old_hide_it(db, iid, uid, mid, "phone")
    acted[iid].append(("phone", phone))

    # 3. The rules took a code for a customer in one sentence; the next one still reads it. Phone as above.
    uid, iid = made("wrong code, phone hidden again", f"Nobody knows what {CODE} means")
    message(db, iid, uid, f"Redemption for folio 12345678 was rejected with code {CODE}.")
    message(db, iid, uid, f"Nobody knows what {CODE} means, so they call the branch.", seq=2)
    phone = made_up()[2]
    mid, _ = message(db, iid, uid, f"Call {phone} after 6.", seq=3)
    _copies(db, iid, f"{CODE} and {phone}")
    _old_hide_it(db, iid, uid, mid, "phone")
    acted[iid].append(("phone", phone))

    # 4. The names pass hid a name the rules of its day did not find, in the words and in the idea's own copies.
    name = made_up_name()
    uid, iid = made("names pass", f"Refunds for {name} are late")
    with monkeypatch.context() as old_rules:
        old_rules.setattr(hide_detect, "people_in", lambda *_a, **_k: [])
        message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
    _copies(db, iid, name)
    with monkeypatch.context() as before_c264:
        before_c264.setattr(desk, "_sweep_previews", lambda *_a, **_k: [])
        assert backfill.run(db, {"ideas": [iid]})["details"] >= 1
    assert name not in "".join(_texts(db, iid).values())  # it reached the idea's own copies

    # 5. The desk hid a name in a title; the idea also has the AMC the rules took for a customer.
    name = made_up_name()
    title = f"{WRONG} refunds for {name} are late"
    uid, iid = made("desk hid, wrong name beside it", title)
    message(db, iid, uid, f"Folio 12345678 {WRONG} came back.")
    _copies(db, iid, f"{WRONG} and {name}")
    with monkeypatch.context() as before_c264:
        before_c264.setattr(desk, "_sweep_previews", lambda *_a, **_k: [])
        at = title.index(name)
        desk_hide(db, iid, source_kind="title", source_id="title", start=at, end=at + len(name), by=reviewer)
    acted[iid].append(("name", name))

    # 6 and 7. "Show it", copies made meanwhile, "Hide it": a sent idea, and a draft.
    for shared in (True, False):
        name = made_up_name()
        uid, iid = made(
            f"name hidden again, {'sent' if shared else 'draft'}", f"{name} waits a week", shared=shared
        )
        mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
        message(db, iid, uid, f"Folio 12345678 {WRONG} came back.", seq=2)
        _copies(db, iid, f"{name} of {WRONG}")
        _old_hide_it(db, iid, uid, mid, "name")
        acted[iid].append(("name", name))

    # 8. The desk hid a name in someone's message. Two people had named the same customer in an ask to that idea, so each
    # ask has a row of the desk's under its own idea (BLD-C235), though the desk never acted there.
    asked = made_up_name()
    words = f"Investors such as {asked} call our branch because the SMS gives a code and not a reason."
    lead_uid, lead = made("desk hid, two asks name the same customer", "Rejection codes confuse investors")
    mid, _ = message(db, lead, lead_uid, words)

    # 9. The first: a draft. Its own first message still reads the name, its title was typed by hand.
    uid, draft = made(
        "an ask, the name typed again, phone hidden again", f"{asked} was told nothing", shared=False
    )
    message(db, draft, uid, words)
    code = db.execute("SELECT contributor_code AS c FROM ideas WHERE id = %s", (draft,)).fetchone()["c"]
    _ask(db, draft, uid, code, lead, f"{asked} wrote to our Pune desk about the same SMS.")
    # 10. The second: sent since, and the desk hid the name on it too. Copies made after that hold it again.
    title = f"{asked} gets a code and no reason"
    sent_uid, sent = made("an ask, and the desk hid it here too", title)
    message(db, sent, sent_uid, words)
    code = db.execute("SELECT contributor_code AS c FROM ideas WHERE id = %s", (sent,)).fetchone()["c"]
    _ask(db, sent, sent_uid, code, lead, f"{asked} wrote to our Pune desk about the same SMS.")

    with monkeypatch.context() as before_c264:
        before_c264.setattr(desk, "_sweep_previews", lambda *_a, **_k: [])
        for iid, kind, source_id, text in ((lead, "message", mid, words), (sent, "title", "title", title)):
            at = text.index(asked)
            desk_hide(
                db, iid, source_kind=kind, source_id=source_id, start=at, end=at + len(asked), by=reviewer
            )
            acted[iid].append(("name", asked))
    _copies(db, sent, asked)
    assert not any(asked in _texts(db, i)["ask"] for i in (draft, sent))  # the desk's hide reached both asks

    again, _ = message(db, draft, uid, f"{asked} rang the branch again today.", seq=2)
    assert asked not in masked_message(db, again)  # hidden as the desk's, from the ask's row
    assert asked in _texts(db, draft)["message1"]
    phone = made_up()[2]
    mid, _ = message(db, draft, uid, f"Call {phone} after 6.", seq=3)
    _copies(db, draft, f"{asked} and {phone}")
    theirs = {"title": f"{asked} was told nothing", "summary": None, "pinned": ["title"]}
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'title', 'filled', %s)",
        (draft, Jsonb(theirs)),
    )
    _old_hide_it(db, draft, uid, mid, "phone")
    acted[draft].append(("phone", phone))

    _, code = person(db)
    near = idea(db, code, title="My statement never came")
    names[near], acted[near] = "a colleague's draft", []
    _previews(db, near, titles)

    read = db.execute(COUNT_FOR_JOB).fetchone()
    print("COUNT_FOR_JOB", {k: read[k] - counted[k] for k in read})
    assert [read[k] - counted[k] for k in read] == [5, 3, 8, 10, 1]

    before = {i: _texts(db, i) for i in names}
    rows = {i: _details(db, i) for i in names}
    audits = {
        i: count(db, "SELECT count(*) AS n FROM audit_log WHERE entity = %s", f"idea:{i}") for i in names
    }
    calls = count(db, "SELECT count(*) AS n FROM llm_calls WHERE %s::text IS NOT NULL", "x")
    # The older builds left what they should have left, so there is something to do.
    for iid, values in acted.items():
        assert all(any(hide_detect.value_places(t, v) for t in before[iid].values()) for _, v in values) or (
            names[iid].startswith("desk hid")
        ), names[iid]

    out = rehidden.run(db, {"ideas": list(names)})

    after = {i: _texts(db, i) for i in names}
    lists = [json.loads(t[near]["part.similar.value"]) for t in (before, after)]
    old_list, new_list = ({i: m for i, m in zip(titles, kept, strict=True)} for kept in lists)
    previews = {
        i for i in titles if _read(old_list[i]) != _read(new_list[i])
    }  # whose preview the job changed
    wrong: list[str] = []
    for iid, what in names.items():
        if iid == near:
            continue
        for key, old in before[iid].items():
            # An idea's own text changes only where it holds a value someone chose to hide, and only there.
            want = old
            for kind, value in acted[iid]:
                want = hide_detect.mask_in(want, value, hide_detect.mask(kind, value))[0]
            if after[iid].get(key) != want:
                wrong.append(f"[{what}] {key}: {old!r} became {after[iid].get(key)!r}, not {want!r}")
        if set(before[iid]) != set(after[iid]):
            wrong.append(f"[{what}] texts added or gone: {set(before[iid]) ^ set(after[iid])}")
        if rows[iid] != _details(db, iid):
            wrong.append(f"[{what}] its list of hidden details changed")
        new = count(db, "SELECT count(*) AS n FROM audit_log WHERE entity = %s", f"idea:{iid}") - audits[iid]
        changed = before[iid] != after[iid], iid in previews
        if new != int(any(changed)):
            wrong.append(f"[{what}] {new} audit rows, (itself, its preview) changed: {changed}")
    # A colleague's preview reads as the idea itself does now: no more, no less.
    if any("my_request" in m for m in new_list.values()):
        wrong.append("a stored list still keeps the person's own team-up note")
    for iid, m in new_list.items():
        now = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
        if _read(m) != (now, f"So it was: {now}.", f"Both say: {now}"):
            wrong.append(f"[{names[iid]}] the preview reads {_read(m)!r}, the idea {now!r}")
    assert count(db, "SELECT count(*) AS n FROM llm_calls WHERE %s::text IS NOT NULL", "x") == calls
    logged = " ".join(str(r.__dict__) for r in caplog.records)
    wrong += [
        f"[{names[i]}] a value in the log" for i, vs in acted.items() if any(v in logged for _, v in vs)
    ]

    rehidden.run(db, {"ideas": list(names)})  # a second run changes nothing
    twice = {i: _texts(db, i) for i in names}
    wrong += [f"[{names[i]}] a second run changed it" for i in names if twice[i] != after[i]]

    # A build of that draft: its first message still reads the name, so what is built from it may; the title is theirs.
    db.execute("UPDATE ideas SET char_count = 200 WHERE id = %s", (draft,))  # enough words for every part
    with db.transaction():
        run_id = runs.begin(db, draft, trigger="edit", message_id=again, new_text=masked_message(db, again))
    assert run_id is not None
    monkeypatch.setattr(runs, "run_agent", _answers(asked, lambda: None))
    runs.execute(run_id)
    built = db.execute(
        "SELECT key, value FROM idea_parts WHERE idea_uuid = %s AND key IN ('title', 'often')", (draft,)
    ).fetchall()
    now = {str(r["key"]): r["value"] for r in built}
    if now["title"].get("title") != theirs["title"]:
        wrong.append(f"a build changed the title the person typed: {now['title']!r}")
    if (
        now["title"].get("summary") != f"The branch rings {asked}."
        or now["often"] != f"Each time {asked} calls"
    ):
        wrong.append(f"a build masked a name the person's own message shows: {now!r}")
    assert wrong == [], f"{len(wrong)} faults, job said {out}:\n" + "\n".join(wrong)
