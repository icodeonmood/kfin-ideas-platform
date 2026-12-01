"""BLD-F114 (DEC-144 (2), amends L-CONVO/7 and DEC-132 on the conversation's side): a message goes while its file is
still being checked. Its sender reads that file as "Being checked", then "Didn’t pass the checks" if it fails, never
with a way to open it (non-negotiables 4 and 8); the review desk and the Ones Committee read it as BLD-B286's grey
row; the crew get only checked files, as before (DEC-129). A message or an answer whose only file the crew do not get
yet is left out for them rather than shown empty, until the file passes, and for good if it fails (lane A's blank
answer in BLD-B287, agreed with lanes B and E). Synthetic people only. A database test: it runs in CI only
(BLD-A251)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest

from convo import post
from convo.messages import send
from convo.reads import conversation
from tests import convo_fixtures as fx

NOW = fx.at(21, 12)  # Saturday 21 November 2026, IST


@pytest.fixture
def db(db: Any) -> Iterator[Any]:
    """The shared `db` fixture, plus clean-up: the people and ideas made here are deleted when the test ends."""
    yield db
    fx.clean(db)


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("convo.adapters.notify_post", lambda *a, **k: None)


def _entries(db: Any, idea: dict[str, Any], who: dict[str, str], kind: str) -> list[dict[str, Any]]:
    return [e for e in conversation(db, idea["idea_id"], who["id"], at=NOW)["entries"] if e["type"] == kind]


def _rows(files: list[dict[str, Any]]) -> list[tuple[str, str | None, str | None]]:
    """Each file as (id, `check` or None when it has none, `view_url` or None)."""
    return [(f["id"], f.get("check"), f.get("view_url")) for f in files]


def _set_state(db: Any, file_id: str, state: str) -> None:
    db.execute("UPDATE attachments SET file_state = %s WHERE id = %s", (state, file_id))


def test_BLD_F114_DEC_144_2_a_message_goes_while_its_file_is_checked_and_its_sender_reads_where_the_checks_stand(
    db: Any,
) -> None:
    kavya = fx.person(db, "Kavya Menon")
    meera = fx.person(db, "Meera Iyer", roles=(("reviewer", None),))
    meghna = fx.person(db, "Meghna Das")
    idea = fx.idea(db, kavya, status="being_built")
    fx.join_crew(db, idea, meghna)
    logs = fx.attachment(db, idea, kavya, file_state="checking", name="week-48-calls.pdf")

    body = {"text": "The call logs.", "file_ids": [logs]}
    out = send(db, idea["idea_id"], kavya["id"], body, at=fx.at(21, 10))
    assert _rows(out["entry"]["files"]) == [(logs, "checking", None)]  # it went; no way to open it yet

    def views() -> dict[str, list[tuple[str, str | None, str | None]]]:
        got: dict[str, list[tuple[str, str | None, str | None]]] = {}
        for who in (kavya, meera, meghna):
            [m] = _entries(db, idea, who, "message")
            assert m["text"] == "The call logs.", who["id"]  # the words reach everyone at once
            got[who["id"]] = _rows(m["files"])
        return got

    seen = views()
    assert seen[kavya["id"]] == [(logs, "checking", None)]  # the sender: "Being checked"
    assert seen[meera["id"]] == [(logs, "checking", None)]  # the desk: BLD-B286's grey row
    assert seen[meghna["id"]] == []  # the crew: checked files only (DEC-129)

    _set_state(db, logs, "infected")
    seen = views()
    assert seen[kavya["id"]] == [(logs, "failed", None)]  # "Didn’t pass the checks", never opens
    assert seen[meera["id"]] == [(logs, "failed", None)]
    assert seen[meghna["id"]] == []

    _set_state(db, logs, "checked")
    seen = views()
    view = f"/api/files/{logs}/view"
    # Checked: the sender reads "Checked" as before, with no `check`; the crew get it now, with its View
    assert seen[kavya["id"]] == [(logs, None, view)]
    assert seen[meghna["id"]] == [(logs, None, view)]
    assert [(f, v) for f, _, v in seen[meera["id"]]] == [(logs, view)]


def test_BLD_F114_the_crew_get_no_message_while_its_only_file_is_held_and_none_if_it_fails(db: Any) -> None:
    kavya = fx.person(db, "Kavya Menon")
    meghna = fx.person(db, "Meghna Das")
    idea = fx.idea(db, kavya, status="being_built")
    fx.join_crew(db, idea, meghna)
    scan = fx.attachment(db, idea, kavya, file_state="checking", name="branch-slip-scan.png")
    register = fx.attachment(db, idea, kavya, file_state="checking", name="dispatch-register.xlsx")
    first = send(db, idea["idea_id"], kavya["id"], {"file_ids": [scan]}, at=fx.at(21, 10))
    second = send(db, idea["idea_id"], kavya["id"], {"file_ids": [register]}, at=fx.at(21, 10, 5))
    first, second = first["entry"]["id"], second["entry"]["id"]

    def ids(who: dict[str, str]) -> list[str]:
        return [m["id"] for m in _entries(db, idea, who, "message")]

    assert ids(kavya) == [first, second]  # the sender reads both, with their rows
    assert ids(meghna) == []  # held: no empty message for the crew

    _set_state(db, scan, "checked")
    _set_state(db, register, "locked")
    assert ids(kavya) == [first, second]
    assert ids(meghna) == [first]  # the scan passed and its message shows; the register never will
    [m] = _entries(db, idea, meghna, "message")
    assert _rows(m["files"]) == [(scan, None, f"/api/files/{scan}/view")]
    [_, failed] = _entries(db, idea, kavya, "message")
    assert _rows(failed["files"]) == [(register, "failed", None)]


def test_BLD_F114_BLD_B287_the_crew_get_an_answer_whose_only_file_is_checked_only_once_it_passes(
    db: Any,
) -> None:
    """The three crew cases lane E asked for: no answers entry while the answer's only file is being checked,
    nothing if it fails, and the entry with its file once it passes. An answer with words always shows."""
    kavya = fx.person(db, "Kavya Menon")
    meera = fx.person(db, "Meera Iyer", roles=(("reviewer", None),))
    meghna = fx.person(db, "Meghna Das")
    idea = fx.idea(db, kavya, status="being_built")
    fx.join_crew(db, idea, meghna)
    set_id = fx.question_set(db, idea, meera, ("evidence", "impact"), fx.at(21, 9))
    [evidence, impact] = [
        str(r["id"])
        for r in db.execute("SELECT id FROM questions WHERE set_id = %s ORDER BY seq", (set_id,)).fetchall()
    ]
    sent = fx.at(21, 9, 30)

    def answer(question_id: str, part: str) -> str:
        """An answer with no words, only a file (L-QUESTIONS.answer/3), sent."""
        aid = str(uuid.uuid4())
        db.execute(
            "INSERT INTO answers (id, question_id, by_code, text_encrypted, added_to, saved_at, sent_at) "
            "VALUES (%s, %s, %s, NULL, %s, %s, %s)",
            (aid, question_id, kavya["code"], part, sent, sent),
        )
        return aid

    a_evidence = answer(evidence, "evidence")
    sms = fx.attachment(db, idea, kavya, file_state="checking", name="sms-screenshot.png", purpose="idea")
    db.execute("UPDATE attachments SET answer_id = %s WHERE id = %s", (a_evidence, sms))
    post(db, str(idea["id"]), "sharer.answered", author_code=kavya["code"], payload={"set_id": set_id, "count": 1},
         question_set_id=set_id, entry_type="answers", at=sent)  # fmt: skip

    def files(who: dict[str, str]) -> list[list[tuple[str, str | None, str | None]]]:
        """Each answers entry this reader gets, as its answers' file rows."""
        return [
            [r for a in e["answers"] for r in _rows(a["files"])] for e in _entries(db, idea, who, "answers")
        ]

    # 1. Being checked: the sender and the desk read the row; the crew get no answers entry at all
    assert files(kavya) == [[(sms, "checking", None)]]
    assert files(meera) == [[(sms, "checking", None)]]
    assert files(meghna) == []

    # 2. It fails: still nothing for the crew
    _set_state(db, sms, "infected")
    assert files(kavya) == [[(sms, "failed", None)]]
    assert files(meghna) == []

    # 3. It passes: the entry, with its file and its View
    _set_state(db, sms, "checked")
    assert files(meghna) == [[(sms, None, f"/api/files/{sms}/view")]]

    # An answer with words shows while its file is checked; only the file waits
    _set_state(db, sms, "checking")
    a_impact = str(uuid.uuid4())
    from onepc.context import seal_text

    db.execute(
        "INSERT INTO answers (id, question_id, by_code, text_encrypted, added_to, saved_at, sent_at) "
        "VALUES (%s, %s, %s, %s, 'impact', %s, %s)",
        (a_impact, impact, kavya["code"], seal_text("answers", "text_encrypted", a_impact, "Synthetic answer 2."),
         sent, sent),
    )  # fmt: skip
    [e] = _entries(db, idea, meghna, "answers")
    assert [(a["id"], a["text"], a["files"]) for a in e["answers"]] == [(a_impact, "Synthetic answer 2.", [])]
    assert [a["id"] for a in _entries(db, idea, kavya, "answers")[0]["answers"]] == [a_evidence, a_impact]


def test_BLD_F114_W_14_an_answer_whose_file_was_removed_reads_s_r2s_line_for_every_reader(db: Any) -> None:
    """Lane E's W-14: an answer with no words whose file was removed (no attachments row left) reads S-R2's own line,
    "The file sent with this answer was removed." (BLD-B280, BLD-B288), for the sharer, the desk and the crew alike,
    with no file name and no row; an answer with words, or one whose file is only held, never does."""
    from desk.questions import ANSWER_FILES_REMOVED
    from onepc.context import seal_text

    kavya = fx.person(db, "Kavya Menon")
    meera = fx.person(db, "Meera Iyer", roles=(("reviewer", None),))
    meghna = fx.person(db, "Meghna Das")
    idea = fx.idea(db, kavya, status="being_built")
    fx.join_crew(db, idea, meghna)
    set_id = fx.question_set(db, idea, meera, ("evidence", "impact"), fx.at(21, 9))
    [evidence, impact] = [
        str(r["id"])
        for r in db.execute("SELECT id FROM questions WHERE set_id = %s ORDER BY seq", (set_id,)).fetchall()
    ]
    sent = fx.at(21, 9, 30)
    emptied, worded = str(uuid.uuid4()), str(uuid.uuid4())
    for aid, qid, part, text in (
        (emptied, evidence, "evidence", None),
        (worded, impact, "impact", "Synthetic answer 2."),
    ):
        sealed = seal_text("answers", "text_encrypted", aid, text) if text else None
        db.execute(
            "INSERT INTO answers (id, question_id, by_code, text_encrypted, added_to, saved_at, sent_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (aid, qid, kavya["code"], sealed, part, sent, sent),
        )
    post(db, str(idea["id"]), "sharer.answered", author_code=kavya["code"], payload={"set_id": set_id, "count": 2},
         question_set_id=set_id, entry_type="answers", at=sent)  # fmt: skip

    for who in (kavya, meera, meghna):
        [e] = _entries(db, idea, who, "answers")
        got = [(a["id"], a["text"], a["files"], a.get("files_removed")) for a in e["answers"]]
        assert got == [(emptied, "", [], ANSWER_FILES_REMOVED), (worded, "Synthetic answer 2.", [], None)], (
            who["id"]
        )
