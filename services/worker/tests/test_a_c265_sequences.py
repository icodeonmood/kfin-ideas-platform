"""THROWAWAY, never merged (lane A's read of BLD-C265). The same random presses on the code before and after it: a name or
a number others could not read before must not be readable after. Writes what others read after each press as JSON lines;
`a_c265_compare.py` compares the two files. Made-up data."""

from __future__ import annotations

import json
import os
import random
import uuid
from typing import Any

import pytest

from hide import backfill, desk_hide, detect, hide_again, hide_message, hide_text, recheck, rehidden, show
from hide.core import HideError, details_for, own_words
from onepc.context import open_text, seal_text
from tests.test_hide_store import hdb, idea, person

pytestmark = pytest.mark.stack
__all__ = ["hdb"]

NAMES = ["Pandey Dhruv", "Murugan Selvam", "Kolluri Rathika", "Dipali Raxqzv", "Gomathi"]
NUMBERS = ["1234567/89", "7654321/12", "१२३४५६७/८९"]
PARTS = ["Selvam", "Murugan", "Rathika", "Raxqzv", "Dipali", "Dhruv", "Pandey"]  # BLD-C270: only a part of a name is found, or hidden by hand
TEXTS = [
    "Folio {f} belongs to {a}. The form came back twice.",
    "We told {a} to wait a week.",
    "We told {a} to wait a week.",
    "{a} called. Folio {f} is late.",
    "{a} called with {b}.",
    "Folio {f} is for {a} and {b}.",
    "The statement for {f} came twice.",
    "{a} rang. We told {b} and {a} to wait.",
    "{a}, {f}, called. {b} waits.",
    "{a} {b} folio {f}.",
    "{a}. Folio {f} is late.",
    "The form came back twice.",
    # BLD-C272: the name model reads the place or the name before a name as part of it
    "Jaipur {a} {f} called.",
    "Jaipur {a} folio {f}. We told {a} to wait.",
    "Dipali Raxqzv {a} PAN ABCPK1234L, folio {f}.",
    "Gomathi {a} folio {f} is late.",
]
SLOTS = ["m1", "m2", "m3", "mine", "theirs"]
OPS = ["save"] * 9 + ["show"] * 4 + ["hide"] * 3 + ["title"] * 2 + ["desk", "pass", "recheck", "recheck", "job"]


def test_the_same_presses(hdb: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    db, n = hdb, int(os.environ.get("SEQ_N", "400"))
    rnd = random.Random(int(os.environ.get("SEQ_SEED", "1")))
    named: set[str] = set()

    def gate(conn: Any, text: str, scope: str) -> detect.Gate:
        return detect.Gate(
            [detect.Found(s, e, "name", v, "gatekeeper") for v in sorted(named) for s, e in detect.occurrences(text, v)],
            checked=True,
        )  # fmt: skip

    monkeypatch.setattr(detect, "gatekeeper_finds", gate)
    uid, code = person(db)
    other, _ = person(db)
    reviewer, _ = person(db)
    with open(os.environ["SEQ_OUT"], "w", encoding="utf-8") as out:
        for case in range(n):
            named.clear()
            iid = idea(db, code, shared=True, title="Forms come back")
            ids = {s: str(uuid.uuid4()) for s in SLOTS}
            kind = {s: "message" if s[0] == "m" and s != "mine" else "conversation" for s in SLOTS}
            by = {s: other if s == "theirs" else uid for s in SLOTS}
            typed: dict[str, str] = {}
            steps = []

            def copy(s: str, ids: Any = ids, kind: Any = kind) -> str:
                table = "idea_messages" if kind[s] == "message" else "conversation_entries"
                row = db.execute(f"SELECT text_encrypted FROM {table} WHERE id = %s", (ids[s],)).fetchone()  # noqa: S608
                return str(open_text(table, "text_encrypted", ids[s], row["text_encrypted"]))

            def save(s: str, text: str, iid: str = iid, ids: Any = ids, kind: Any = kind, by: Any = by) -> None:
                with db.transaction():
                    done = hide_message(
                        db, iid, text, by=by[s], source=kind[s], source_id=ids[s], gatekeeper=False
                    )
                    if kind[s] == "message":
                        db.execute(
                            "INSERT INTO idea_messages (id, idea_uuid, seq, via, text_encrypted, char_count) "
                            "VALUES (%s, %s, %s, 'typed', %s, %s) ON CONFLICT (id) DO UPDATE SET "
                            "text_encrypted = EXCLUDED.text_encrypted",
                            (ids[s], iid, int(s[1]), seal_text("idea_messages", "text_encrypted", ids[s], done.masked),
                             len(text)),
                        )  # fmt: skip
                    else:
                        db.execute(
                            "INSERT INTO conversation_entries (id, idea_uuid, type, author_user_id, text_encrypted) "
                            "VALUES (%s, %s, 'message', %s, %s) ON CONFLICT (id) DO UPDATE SET "
                            "text_encrypted = EXCLUDED.text_encrypted",
                            (ids[s], iid, by[s],
                             seal_text("conversation_entries", "text_encrypted", ids[s], done.masked)),
                        )  # fmt: skip

            def rows(s: str, value: str, state: str, iid: str = iid, ids: Any = ids, kind: Any = kind) -> list[str]:
                words = own_words(db, kind[s], ids[s], idea_uuid=iid) or ""
                return [
                    str(d["id"])
                    for d in details_for(db, iid, kind[s], ids[s])
                    if d["state"] == state
                    and d["span_start"] is not None
                    and words[int(d["span_start"]) : int(d["span_end"])].lower() == value.lower()
                ]

            for step in range(rnd.randint(5, 14)):
                op = "save" if step < 2 else rnd.choice(OPS)
                s, value = rnd.choice(SLOTS), rnd.choice([*NAMES, *NAMES, *NUMBERS, *PARTS])
                a, b = rnd.sample(NAMES[: rnd.choice([2, 3, 5])], 2)
                if rnd.random() < 0.15:
                    a = a.lower()
                text = rnd.choice(TEXTS).format(a=a, b=b, f=rnd.choice(NUMBERS))
                which, did, err = rnd.random(), True, ""
                try:
                    if op == "save":
                        if s in typed and which < 0.25:
                            text = typed[s]  # the same words again
                        typed[s] = text
                        save(s, text)
                    elif op in ("show", "hide"):
                        found = rows(s, value, "hidden" if op == "show" else "shown") if s in typed else []
                        did = bool(found)
                        for hid in found[:1]:
                            if op == "show":
                                show(db, iid, hid, reason="made_up_example", by=by[s])
                            else:
                                hide_again(db, iid, hid, by=by[s])
                    elif op == "title":
                        masked, _ = hide_text(db, iid, text, by=uid, source="edit")
                        db.execute("UPDATE ideas SET title = %s WHERE id = %s", (masked, iid))
                    elif op == "desk":
                        did = False
                        for t in [x for x in SLOTS if x in typed]:
                            now = copy(t)
                            at = now.find(value)
                            if at >= 0:
                                desk_hide(
                                    db, iid, source_kind=kind[t], source_id=ids[t], start=at, end=at + len(value),
                                    by=reviewer, selected=value,
                                )  # fmt: skip
                                did = True
                                break
                    elif op == "pass":
                        backfill.run(db, {"ideas": [iid]})
                    elif op == "job":
                        rehidden.run(db, {"ideas": [iid]})
                    elif op == "recheck" and s in typed:
                        if which < 0.5:
                            named.add(rnd.choice([*NAMES, *PARTS]))
                        recheck.run(db, {"idea_uuid": iid, "source": kind[s], "source_id": ids[s], "by": by[s]})
                except HideError as exc:
                    did, err = False, exc.code if hasattr(exc, "code") else str(exc)
                seen = {t: copy(t) for t in SLOTS if t in typed}
                title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
                shown = [
                    [t, (own_words(db, kind[t], ids[t], idea_uuid=iid) or "")[int(d["span_start"]) : int(d["span_end"])]]
                    for t in SLOTS if t in typed
                    for d in details_for(db, iid, kind[t], ids[t])
                    if d["state"] == "shown" and d["span_start"] is not None
                ]  # fmt: skip
                steps.append(
                    {"op": op, "slot": s, "value": value, "text": text, "did": did, "err": err, "seen": seen,
                     "title": title, "typed": dict(typed), "shown": shown}
                )  # fmt: skip
            again = {}
            for s in typed:  # the same words saved once more give the same copy
                before = copy(s)
                save(s, typed[s])
                again[s] = before == copy(s)
            # Nothing pressed and nothing else saved in between: a second save must give the same copy (lane C, 4 Dec)
            twice, rounds = {}, []
            for s in typed:
                save(s, typed[s])
                first = copy(s)
                save(s, typed[s])
                twice[s] = [first, copy(s)]
            for _ in range(2):  # every text saved once more, in order: after the first full round nothing may move
                for s in typed:
                    save(s, typed[s])
                rounds.append({s: copy(s) for s in typed})
            out.write(
                json.dumps(
                    {"case": case, "steps": steps, "same_again": again, "twice": twice, "rounds": rounds}, ensure_ascii=False
                )
                + "\n"
            )
