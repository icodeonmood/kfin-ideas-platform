"""Lane A's read of BLD-C264: the one-time job on ideas as the builds on the server left them (lane E, 4 Dec).

A mix on one database, not one clean case at a time: names the pass hid, words the name rules took for a customer's by
mistake, a desk hide, "Hide it" as it was before BLD-C264, on a sent idea and on a draft, and colleagues' drafts that
keep previews of them. Every text others can read is taken before and after the job and compared, so anything the job
changes that nobody chose to hide shows up, wherever it is. Synthetic values only. Throwaway branch, never merged."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from core.crypto import decrypt_json, encrypt_json
from hide import backfill, desk, desk_hide, rehidden, show
from hide import core as hide_core
from hide import detect as hide_detect
from hide.core import details_for
from onepc.context import sealed_context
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

__all__ = ["hdb"]  # the fixture, used by name

# For r9's IT pack: how many ideas the job will look at, and why. Counts only.
COUNT_FOR_JOB = (
    "SELECT count(DISTINCT a.entity) FILTER (WHERE a.action = 'hide.rehidden') AS ideas_hidden_again, "
    "count(DISTINCT a.entity) FILTER (WHERE a.action = 'hide.desk_hidden') AS ideas_desk_hidden, "
    "count(DISTINCT a.entity) AS ideas_either, "
    "count(DISTINCT a.entity) FILTER (WHERE i.idea_id IS NOT NULL) AS already_sent "
    "FROM audit_log a JOIN ideas i ON a.entity = 'idea:' || i.id::text "
    "WHERE a.action IN ('hide.rehidden', 'hide.desk_hidden')"
)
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


def _previews(db: Any, near: str, ideas: dict[str, str]) -> None:
    """The list a colleague's draft kept: each idea as it read then (`ideas`: id -> its title at that moment)."""
    kept = []
    for iid, title in ideas.items():
        ref = db.execute("SELECT idea_id FROM ideas WHERE id = %s", (iid,)).fetchone()["idea_id"]
        shown = {"id": str(ref), "title": title, "in_their_words": f"So it was: {title}."}
        kept.append({"idea": shown, "strength": "close", "reason": f"Both say: {title}"})
    db.execute(
        "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
        (near, Jsonb(kept)),
    )


def test_lane_a_the_job_on_ideas_as_the_older_builds_left_them(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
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
        before_c264.setattr(desk, "_sweep_previews", lambda *_a, **_k: 0)
        assert backfill.run(db, {"ideas": [iid]})["details"] >= 1
    assert name not in "".join(_texts(db, iid).values())  # it reached the idea's own copies

    # 5. The desk hid a name in a title; the idea also has the AMC the rules took for a customer.
    name = made_up_name()
    title = f"{WRONG} refunds for {name} are late"
    uid, iid = made("desk hid, wrong name beside it", title)
    message(db, iid, uid, f"Folio 12345678 {WRONG} came back.")
    _copies(db, iid, f"{WRONG} and {name}")
    with monkeypatch.context() as before_c264:
        before_c264.setattr(desk, "_sweep_previews", lambda *_a, **_k: 0)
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

    _, code = person(db)
    near = idea(db, code, title="My statement never came")
    names[near], acted[near] = "a colleague's draft", []
    _previews(db, near, titles)

    read = db.execute(COUNT_FOR_JOB).fetchone()
    print("COUNT_FOR_JOB", {k: read[k] - counted[k] for k in read})
    assert [read[k] - counted[k] for k in read] == [4, 1, 5, 4]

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
        if new != int(before[iid] != after[iid]):
            wrong.append(f"[{what}] {new} audit rows, changed: {before[iid] != after[iid]}")
    # A colleague's preview reads as the idea itself does now: no more, no less.
    kept = json.loads(after[near]["part.similar.value"])
    for m, iid in zip(kept, titles, strict=True):
        now = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
        reads = (m["idea"]["title"], m["idea"]["in_their_words"], m["reason"])
        if reads != (now, f"So it was: {now}.", f"Both say: {now}"):
            wrong.append(f"[{names[iid]}] the preview reads {reads!r}, the idea {now!r}")
    assert count(db, "SELECT count(*) AS n FROM llm_calls WHERE %s::text IS NOT NULL", "x") == calls
    logged = " ".join(str(r.__dict__) for r in caplog.records)
    wrong += [
        f"[{names[i]}] a value in the log" for i, vs in acted.items() if any(v in logged for _, v in vs)
    ]

    rehidden.run(db, {"ideas": list(names)})  # a second run changes nothing
    again = {i: _texts(db, i) for i in names}
    wrong += [f"[{names[i]}] a second run changed it" for i in names if again[i] != after[i]]
    assert wrong == [], f"{len(wrong)} faults, job said {out}:\n" + "\n".join(wrong)
