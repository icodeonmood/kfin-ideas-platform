"""BLD-B297 (DEC-127, DEC-107), the whole timeline: a file in which the checks found a customer detail, on a message or
an answer, is a row with its View for the review desk, the Ones Committee and the person who added it. Before, a message
with only that file was an empty one for all three. The crew, and the idea's sharer for a file the desk added, get
exactly what they get while the file is still being checked: no row, and no entry when it is all the message or answer
has (DEC-149, BLD-F114). The file's name is the masked one for every reader. Lane F's fixtures; synthetic people, files
and values only (non-negotiable 11). A database test: it runs in CI only (BLD-A251)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from convo import post
from convo.messages import send
from convo.reads import conversation
from hide.files import hide_name
from ideapage.read import entry_count
from tests import convo_fixtures as fx

NOW = fx.at(21, 12)  # Saturday 21 November 2026, IST
FOUND = "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it."


@pytest.fixture
def db(db: Any) -> Iterator[Any]:
    """The shared `db` fixture, plus clean-up: the people and ideas made here are deleted when the test ends."""
    yield db
    fx.clean(db)


@pytest.fixture(autouse=True)
def notices(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every notice the conversation asks for, as words: what an email or an Inbox line could be made from."""
    sent: list[str] = []
    monkeypatch.setattr("convo.adapters.notify_post", lambda *a, **k: sent.append(repr((a[1:], k))))
    return sent


def _read(db: Any, idea: dict[str, Any], who: dict[str, str]) -> dict[str, Any]:
    return conversation(db, idea["idea_id"], who["id"], at=NOW)


def _found(db: Any, file_id: str) -> None:
    """As lane C's check leaves a file with a customer detail (DEC-107)."""
    db.execute(
        "UPDATE attachments SET file_state = 'personal_data_found', state = 'quarantine', checks = %s WHERE id = %s",
        (Jsonb({"result": "found", "found": [{"kind": "phone", "page": 2}]}), file_id),
    )


def _row(f: dict[str, Any]) -> tuple[str, bool | None, str | None, str | None]:
    return f["id"], f.get("customer_detail"), f.get("view_url"), f.get("problem")


def test_BLD_B297_DEC_127_a_message_with_only_a_found_file_is_its_row_for_whoever_may_open_it(
    db: Any,
) -> None:
    kavya = fx.person(db, "Kavya Menon")
    meera = fx.person(db, "Meera Iyer", roles=(("reviewer", None),))
    rohan = fx.person(db, "Rohan Mehta", roles=(("committee", None),))
    meghna = fx.person(db, "Meghna Das")
    idea = fx.idea(db, kavya, status="being_built")
    fx.join_crew(db, idea, meghna)
    log = fx.attachment(db, idea, kavya, file_state="checking", name="to-be-masked.pdf")
    shown = hide_name(db, str(idea["id"]), "9876543210 call log.pdf", by=kavya["id"], att_id=log)
    db.execute("UPDATE attachments SET name = %s WHERE id = %s", (shown, log))
    assert "9876543210" not in shown and shown.endswith("call log.pdf")
    entry = send(db, idea["idea_id"], kavya["id"], {"file_ids": [log]}, at=fx.at(21, 10))["entry"]["id"]

    crew, count = _read(db, idea, meghna), entry_count(db, str(idea["id"]))
    assert entry not in [e["id"] for e in crew["entries"]]  # held while it is checked (BLD-F114)
    _found(db, log)

    view = f"/api/files/{log}/view"
    for who, line in ((kavya, FOUND), (meera, None), (rohan, None)):
        read = _read(db, idea, who)
        [m] = [e for e in read["entries"] if e["id"] == entry]
        assert [_row(f) for f in m["files"]] == [(log, True, view, line)], who["id"]
        assert m["files"][0]["name"] == shown  # the masked name, for the person who added it too
        assert "9876543210" not in json.dumps(read, default=str), who["id"]

    # The crew, and the count on the idea's page: exactly as while the file was being checked
    assert _read(db, idea, meghna) == crew
    assert entry_count(db, str(idea["id"])) == count


def test_BLD_B297_DEC_127_a_file_the_desk_added_stays_off_the_sharers_screen_and_notices(
    db: Any, notices: list[str]
) -> None:
    """DEC-127: never for the idea's own sharer who did not add it. The words of the message still reach them."""
    kavya = fx.person(db, "Kavya Menon")
    meera = fx.person(db, "Meera Iyer", roles=(("reviewer", None),))
    devika = fx.person(db, "Devika Shah", roles=(("reviewer", None),))
    idea = fx.idea(db, kavya)
    worded = fx.attachment(db, idea, meera, file_state="checking", name="similar-cases.xlsx")
    alone = fx.attachment(db, idea, meera, file_state="checking", name="similar-cases-2.xlsx")
    ref = idea["idea_id"]
    one = send(db, ref, meera["id"], {"text": "Similar cases.", "file_ids": [worded]}, at=fx.at(21, 10))
    two = send(db, ref, meera["id"], {"file_ids": [alone]}, at=fx.at(21, 10, 5))
    ids = [one["entry"]["id"], two["entry"]["id"]]
    before, told = _read(db, idea, kavya), list(notices)
    assert told  # the sharer is told that the desk wrote, and never which file came with it
    assert not any(x in n for n in told for x in (worded, alone, "similar-cases"))
    _found(db, worded)
    _found(db, alone)

    def rows(who: dict[str, str]) -> list[tuple[str, list[Any]]]:
        return [
            (e["id"], [_row(f) for f in e["files"]])
            for e in _read(db, idea, who)["entries"]
            if e["id"] in ids
        ]

    def each(line: str | None) -> list[tuple[str, list[Any]]]:
        return [
            (i, [(f, True, f"/api/files/{f}/view", line)]) for i, f in zip(ids, (worded, alone), strict=True)
        ]

    assert rows(meera) == each(FOUND)  # she added them
    assert rows(devika) == each(None)  # another reviewer
    assert rows(kavya) == [(ids[0], [])]  # the words, with no row; and no entry for the file alone
    assert _read(db, idea, kavya) == before
    assert notices == told


def test_BLD_B297_DEC_107_an_answers_found_file_is_a_row_for_the_desk_and_its_sharer_never_the_crew(
    db: Any,
) -> None:
    kavya = fx.person(db, "Kavya Menon")
    meera = fx.person(db, "Meera Iyer", roles=(("reviewer", None),))
    rohan = fx.person(db, "Rohan Mehta", roles=(("committee", None),))
    meghna = fx.person(db, "Meghna Das")
    idea = fx.idea(db, kavya, status="being_built")
    fx.join_crew(db, idea, meghna)
    set_id = fx.question_set(db, idea, meera, ("evidence",), fx.at(21, 9))
    question = db.execute("SELECT id FROM questions WHERE set_id = %s", (set_id,)).fetchone()["id"]
    sent, answer = fx.at(21, 9, 30), str(uuid.uuid4())
    db.execute(  # an answer with no words, only a file (L-QUESTIONS.answer/3)
        "INSERT INTO answers (id, question_id, by_code, text_encrypted, added_to, saved_at, sent_at) "
        "VALUES (%s, %s, %s, NULL, 'evidence', %s, %s)",
        (answer, question, kavya["code"], sent, sent),
    )
    sms = fx.attachment(db, idea, kavya, file_state="checking", name="sms-screenshot.png", purpose="idea")
    db.execute("UPDATE attachments SET answer_id = %s WHERE id = %s", (answer, sms))
    post(db, str(idea["id"]), "sharer.answered", author_code=kavya["code"], payload={"set_id": set_id, "count": 1},
         question_set_id=set_id, entry_type="answers", at=sent)  # fmt: skip
    crew = _read(db, idea, meghna)
    assert [e for e in crew["entries"] if e["type"] == "answers"] == []
    _found(db, sms)

    for who, line in ((kavya, FOUND), (meera, None), (rohan, None)):
        [e] = [x for x in _read(db, idea, who)["entries"] if x["type"] == "answers"]
        [a] = e["answers"]
        assert [_row(f) for f in a["files"]] == [(sms, True, f"/api/files/{sms}/view", line)], who["id"]
        assert "files_removed" not in a
    assert _read(db, idea, meghna) == crew
