"""BLD-B286 (DEC-144 (2)), the conversation's half: the review desk and the Ones Committee read a file still being
checked, or one that failed, on a message or an answer as a row with its `check` and no View link (non-negotiables 4
and 8; `convo.reads.sees_unchecked`); a checked file keeps its link and reads `check` "checked". Everyone else reads
checked files only, as before, with no `check` (DEC-129, BLD-F062). Lane F's fixtures and their OK on convo/;
synthetic people only. A database test: it runs in CI only (BLD-A251)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from convo import post
from convo.messages import send
from convo.reads import conversation
from tests import convo_fixtures as fx

NOW = fx.at(21, 10, 30)  # Saturday 21 November 2026, IST


@pytest.fixture
def db(db: Any) -> Iterator[Any]:
    """The shared `db` fixture, plus clean-up: the people and ideas made here are deleted when the test ends."""
    yield db
    fx.clean(db)


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("convo.adapters.notify_post", lambda *a, **k: None)


def _message_files(db: Any, idea: dict[str, Any], who: dict[str, str]) -> list[dict[str, Any]]:
    [m] = [
        e for e in conversation(db, idea["idea_id"], who["id"], at=NOW)["entries"] if e["type"] == "message"
    ]
    return list(m.get("files", []))


def _answer_files(db: Any, idea: dict[str, Any], who: dict[str, str]) -> list[dict[str, Any]]:
    [a] = [
        e for e in conversation(db, idea["idea_id"], who["id"], at=NOW)["entries"] if e["type"] == "answers"
    ]
    return [f for x in a["answers"] for f in x["files"]]


def test_BLD_B286_DEC_144_2_the_desk_and_the_committee_read_unchecked_files_as_rows_that_never_open(
    db: Any,
) -> None:
    kavya = fx.person(db, "Kavya Menon")
    meera = fx.person(db, "Meera Iyer", roles=(("reviewer", None),))
    rohan = fx.person(db, "Rohan Mehta", roles=(("committee", None),))
    meghna = fx.person(db, "Meghna Das")
    idea = fx.idea(db, kavya, status="being_built")
    fx.join_crew(db, idea, meghna)
    ok = fx.attachment(db, idea, kavya, name="branch-call-log.pdf")
    checking = fx.attachment(db, idea, kavya, name="week-48-calls.pdf")
    failed = fx.attachment(db, idea, kavya, name="slip-scan.pdf")
    send(db, idea["idea_id"], kavya["id"], {"text": "The call logs.", "file_ids": [ok, checking, failed]},
         at=fx.at(21, 10))  # fmt: skip
    # Held as lane C's gatekeeper switch holds them (the send itself waits for F114): one checking, one infected
    db.execute("UPDATE attachments SET file_state = 'checking' WHERE id = %s", (checking,))
    db.execute("UPDATE attachments SET file_state = 'infected' WHERE id = %s", (failed,))
    # And the same on an answer's files
    set_id = fx.question_set(db, idea, meera, ("evidence",), fx.at(21, 9))
    fx.answer_all(db, set_id, kavya, fx.at(21, 9, 30))
    answer = db.execute(
        "SELECT a.id FROM answers a JOIN questions q ON q.id = a.question_id WHERE q.set_id = %s", (set_id,)
    ).fetchone()["id"]
    a_ok = fx.attachment(db, idea, kavya, name="sms-screenshot.png", purpose="idea")
    a_checking = fx.attachment(db, idea, kavya, file_state="checking", name="sms-2.png", purpose="idea")
    a_failed = fx.attachment(db, idea, kavya, file_state="locked", name="register.xlsx", purpose="idea")
    db.execute(
        "UPDATE attachments SET answer_id = %s WHERE id = ANY(%s)", (answer, [a_ok, a_checking, a_failed])
    )
    post(db, str(idea["id"]), "sharer.answered", author_code=kavya["code"], payload={"set_id": set_id, "count": 1},
         question_set_id=set_id, entry_type="answers", at=fx.at(21, 9, 30))  # fmt: skip

    for reader in (meera, rohan):  # the review desk and the Ones Committee
        rows = [(x["id"], x["check"], x.get("view_url")) for x in _message_files(db, idea, reader)]
        assert rows == [
            (ok, "checked", f"/api/files/{ok}/view"),
            (checking, "checking", None),
            (failed, "failed", None),
        ], reader["id"]
        rows = [(x["id"], x["check"], x.get("view_url")) for x in _answer_files(db, idea, reader)]
        assert rows == [
            (a_ok, "checked", f"/api/files/{a_ok}/view"),
            (a_checking, "checking", None),
            (a_failed, "failed", None),
        ], reader["id"]

    # The crew reads the checked files only, with their link and no `check` (DEC-129, unchanged)
    assert [(x["id"], "check" in x) for x in _message_files(db, idea, meghna)] == [(ok, False)]
    assert [(x["id"], "check" in x) for x in _answer_files(db, idea, meghna)] == [(a_ok, False)]
