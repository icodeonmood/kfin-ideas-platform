"""BLD-B297 (DEC-127, DEC-107): in an idea's conversation, a file in which the checks found a customer detail is a row
with its View for the review desk, the Ones Committee and the person who added it, who may already open it on lane C's
route. The crew, and the idea's sharer for a file they did not add, get no row. The real reads (`convo.reads._files` and
`_answer_files`) over a stand-in connection that answers as `attachments` does, so it runs without a database; the
whole timeline is in test_1pc_convo_b297_found_rows_db.py. Synthetic people and files only (non-negotiable 11)."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from typing import Any, cast

import pytest

from attachments.files import Viewer, rights
from convo import reads
from convo.access import Reader
from convo.render import Ctx
from convo.store import UNKNOWN
from core.db import Conn

KAVYA, MEERA, MEGHNA = "CTR-4f2a91", "CTR-7b3e05", "CTR-90c1d4"
ENTRY = "6c1f6a0e-0000-4000-8000-0000000002a7"
FOUND = "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it."
STATES = ("checked", "hidden_checked", "checking", "infected", "locked", "too_big", "upload_failed")


def _row(file_state: str | None = "personal_data_found", by: str = KAVYA, **over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "ATT-2026-000931", "kind": "file", "name": "returns [phone number].pdf", "mime": "application/pdf",
        "bytes": 143_360, "pages": 3, "item_count": None, "file_state": file_state, "state": "quarantine",
        "checks": {"found": [{"kind": "phone", "page": 2}]}, "hidden_note": None, "uploaded_by_code": by,
        "created_at": dt.datetime(2026, 11, 21, 4, 30, tzinfo=dt.UTC), "owner": ENTRY,
    }  # fmt: skip
    return {**row, **over}


class _Conn:
    """`attachments`, answering `_FILE_SQL` as Postgres would: the rows in the states asked for, or an old clean one."""

    def __init__(self, *rows: dict[str, Any]) -> None:
        self.rows = rows

    def execute(self, sql: str, params: tuple[list[str], list[str]]) -> Any:
        states = params[1]
        got = [
            r
            for r in self.rows
            if r["file_state"] in states or (r["file_state"] is None and r["state"] == "clean")
        ]
        return SimpleNamespace(fetchall=lambda: got)


READERS = {
    "desk": Reader(user_id="u-meera", code=MEERA, desk=True, files=True),
    "committee": Reader(user_id="u-rohan", code=None, committee=True, files=True),
    "adder": Reader(user_id="u-kavya", code=KAVYA, sharer=True, files=True),
    "crew": Reader(user_id="u-meghna", code=MEGHNA, crew=True),
    "sharer": Reader(user_id="u-ravi", code="CTR-11aa22", sharer=True, files=True),
    "build": Reader(user_id="u-arjun", code="CTR-33bb44", build=True),
    "mentioned": Reader(user_id="u-prakash", code="CTR-55cc66", mentioned=True),
    "admin": Reader(user_id="u-sanjay", code="CTR-77dd88", crew=True, files=True),
}


def _get(who: str, *rows: dict[str, Any], of: str = "message") -> list[dict[str, Any]]:
    conn = cast(Conn, _Conn(*rows))
    people = cast(Any, SimpleNamespace(by_code=lambda _code: UNKNOWN))
    ctx = Ctx(conn, people, READERS[who], {"id": "i", "contributor_code": KAVYA})
    got = reads._files(conn, ctx, [ENTRY]) if of == "message" else reads._answer_files(ctx, [ENTRY])
    return got.get(ENTRY, [])


@pytest.mark.parametrize("of", ["message", "answer"])
@pytest.mark.parametrize("who", ["desk", "committee", "adder"])
def test_BLD_B297_DEC_127_whoever_may_open_a_found_file_gets_its_row(who: str, of: str) -> None:
    [f] = _get(who, _row(), of=of)
    assert (f["state"], f["customer_detail"]) == ("personal_data_found", True)
    # lane C's route, which decides again and audits the opening
    assert f["view_url"] == "/api/files/ATT-2026-000931/view"


@pytest.mark.parametrize("of", ["message", "answer"])
@pytest.mark.parametrize("who", ["crew", "sharer", "build", "mentioned", "admin"])
def test_BLD_B297_DEC_107_nobody_else_gets_a_row_for_it(who: str, of: str) -> None:
    assert _get(who, _row(), of=of) == []


def test_BLD_B297_the_rows_follow_lane_cs_rule_for_who_opens_one() -> None:
    """The row and `GET /files/:id/view` agree, person by person, for a message's file and for an answer's."""
    viewers = {
        "desk": Viewer(desk=True), "committee": Viewer(desk=True), "adder": Viewer(uploader=True, sharer=True, lead=True),
        "crew": Viewer(crew=True), "sharer": Viewer(sharer=True, crew=True, lead=True), "build": Viewer(),
        "mentioned": Viewer(), "admin": Viewer(crew=True),
    }  # fmt: skip
    assert viewers.keys() == READERS.keys()
    for who, viewer in viewers.items():
        for of in ("message", "answer"):
            _, opens = rights(
                "personal_data_found", "file", draft=False, answer_unsent=False, viewer=viewer,
                conversation=of == "message",
            )  # fmt: skip
            assert bool(_get(who, _row(), of=of)) is opens, (who, of)


def test_BLD_B297_BLD_B289_only_the_person_who_added_it_reads_the_found_line() -> None:
    assert _get("adder", _row())[0]["problem"] == FOUND
    assert "problem" not in _get("desk", _row())[0]
    assert "problem" not in _get("committee", _row())[0]
    # a reviewer who added the file themselves: theirs, so the line is theirs too
    assert _get("desk", _row(by=MEERA))[0]["problem"] == FOUND
    # the check kept no kinds: the line's second sentence alone, as S-06 (BLD-B289)
    assert _get("adder", _row(checks={}))[0]["problem"] == FOUND.partition(". ")[2]


@pytest.mark.parametrize("file_state", [*STATES, None])
def test_BLD_B297_a_file_with_no_detail_found_is_never_marked(file_state: str | None) -> None:
    rows = [(who, f) for who in READERS for f in _get(who, _row(file_state, state="clean"))]
    assert rows  # the desk gets every one of them
    for who, f in rows:
        assert "customer_detail" not in f and "problem" not in f, who


def test_BLD_B297_the_rows_name_is_the_stored_masked_one_for_every_reader() -> None:
    for who in ("desk", "committee", "adder"):
        assert _get(who, _row())[0]["name"] == "returns [phone number].pdf", who
