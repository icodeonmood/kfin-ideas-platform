"""BLD-B289 (lane E's ruling on S-06's found-file words): the sharer's idea page reads, under a file with a customer
detail found, C-FILE.row's found line for the person who added it (lane C's `problem_line`): on an answer's files
(`desk.asking.answers_by_part`) and on the idea's own files (`ideapage.read.files` now selects the checks' record).
Nobody else gets it. Codes only, as the check stores them; synthetic people and files (non-negotiable 11). A database
test: it runs in CI only (BLD-A251)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from attachments import store
from core.db import Conn
from desk import asking
from ideapage import read
from ideapage.sharer import _file
from tests import convo_fixtures as fx
from tests import desk_fixtures as f
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes what the helpers made)

FOUND = "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it."


@pytest.fixture
def repo(company_repo: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    from core.config import get_settings

    monkeypatch.setenv("COMPANY_REPO_PATH", str(company_repo))
    get_settings.cache_clear()
    yield company_repo
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture
def cast(db: Conn, repo: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    _ = repo
    monkeypatch.setattr(store, "delete", lambda bucket, key: None)  # no object store here
    f.install_fake_notify(monkeypatch)
    kavya = f.person(db, "Kavya Menon")
    return {
        "kavya": kavya, "meera": f.person(db, "Meera Iyer", roles=("reviewer",)), "idea": f.idea(db, kavya),
    }  # fmt: skip


def _found(db: Conn, att_id: str) -> None:
    db.execute(
        "UPDATE attachments SET checks = %s WHERE id = %s",
        (Jsonb({"found": [{"kind": "phone", "page": 2}]}), att_id),
    )


def test_BLD_B289_S_06_an_answers_found_file_reads_the_line_for_its_sharer_only(
    db: Conn, cast: dict[str, Any]
) -> None:
    idea, kavya = cast["idea"], cast["kavya"]
    sent = asking.send_set(
        db, idea["idea_id"], cast["meera"]["id"],
        {"questions": [{"part": "evidence", "text": "Can you add the November call log for branch R07?"}],
         "time_to_answer": "3d"},
        f.at(16, 9),
    )  # fmt: skip
    found = str(
        fx.attachment(db, idea, kavya, file_state="personal_data_found", name="log-R07.pdf", purpose="idea")
    )
    clean = str(fx.attachment(db, idea, kavya, file_state="checked", name="log-R08.pdf", purpose="idea"))
    other = str(
        fx.attachment(db, idea, kavya, file_state="personal_data_found", name="log-R09.pdf", purpose="idea")
    )
    _found(db, found)
    _found(db, other)
    asking.save_answer(
        db, sent["questions"][0]["id"], kavya["id"], "Two branches.", [found, clean, other], f.at(16, 10)
    )
    assert asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 13))["sent"] == 1
    # A file someone else added (a co-sharer credited through a merge): its found line is theirs, never Kavya's
    db.execute("UPDATE attachments SET uploaded_by_code = %s WHERE id = %s", ("CTR-7b3e05", other))

    mine = asking.answers_by_part(db, idea["id"], kavya["code"])["evidence"][0]["files"]
    assert [(x["name"], x.get("problem")) for x in mine] == [
        ("log-R07.pdf", FOUND),
        ("log-R08.pdf", None),
        ("log-R09.pdf", None),
    ]
    others = asking.answers_by_part(db, idea["id"], None)["evidence"][0]["files"]
    assert [x.get("problem") for x in others] == [None, None, None]


def test_BLD_B289_S_06_the_ideas_own_found_file_reads_the_line(db: Conn, cast: dict[str, Any]) -> None:
    idea, kavya = cast["idea"], cast["kavya"]
    found = str(
        fx.attachment(db, idea, kavya, file_state="personal_data_found", name="returns.pdf", purpose="idea")
    )
    _found(db, found)
    rows = {r["id"]: r for r in read.files(db, str(idea["id"]))}
    assert _file(rows[found], kavya["code"]).get("problem") == FOUND
    assert "problem" not in _file(rows[found], "CTR-0000aa")
