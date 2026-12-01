"""BLD-B286 (DEC-144 (2); S-R2.left/2, S-R2.left/3, L-MERGE.effects/3): the review desk lists a file still being
checked as a grey "Being checked" row and one that failed as "Didn’t pass the checks", neither with a way to open it
(non-negotiables 4 and 8); a file that passed both checks keeps its badge and its "Open". Each listed file carries
`check` (`attachments.files.file_check`). The Attached part's words stay on the files past their checks. Synthetic
people and files only (non-negotiable 11). A database test: it runs in CI only (BLD-A251)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from core.db import Conn
from desk import asking, reads
from tests import convo_fixtures as fx
from tests import desk_fixtures as f
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes what the helpers made)

NOW = f.at(16, 15)  # Monday 16 November 2026, 3 pm IST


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
    f.install_fake_notify(monkeypatch)
    kavya = f.person(db, "Kavya Menon")
    return {
        "kavya": kavya, "meera": f.person(db, "Meera Iyer", roles=("reviewer",)), "idea": f.idea(db, kavya),
    }  # fmt: skip


def _file(db: Conn, cast: dict[str, Any], name: str, file_state: str) -> str:
    return fx.attachment(db, cast["idea"], cast["kavya"], file_state=file_state, name=name, purpose="idea")


def test_BLD_B286_DEC_144_2_the_attachments_card_lists_checking_and_failed_files_that_never_open(
    db: Conn, cast: dict[str, Any]
) -> None:
    """S-R2.left/2: a checked file has its badge and "Open"; one still being checked (whatever it waits on) and one
    that failed are rows with no "Open"; the Attached part (S-R2.left/3) names only the checked one."""
    _file(db, cast, "branch-returns.xlsx", "checked")
    waiting = _file(db, cast, "call-log-week-47.pdf", "checking")
    db.execute(
        'UPDATE attachments SET checks = checks || \'{"waiting_for": "gatekeeper"}\'::jsonb WHERE id = %s',
        (waiting,),
    )
    _file(db, cast, "scan-of-slip.pdf", "infected")
    _file(db, cast, "locked-register.xlsx", "locked")
    page = reads.reviewer_idea(db, cast["idea"]["idea_id"], cast["meera"]["id"], NOW)
    rows = [
        (a["title"], a["check"], a["checked"], a["action"]) for a in page["artefacts"] if a["kind"] == "file"
    ]
    assert rows == [
        ("branch-returns.xlsx", "checked", True, "Open"),
        ("call-log-week-47.pdf", "checking", False, ""),
        ("scan-of-slip.pdf", "failed", False, ""),
        ("locked-register.xlsx", "failed", False, ""),
    ]
    evidence = next(p for p in page["parts"] if p["part"] == "evidence")
    assert "branch-returns.xlsx" in evidence["text"]
    for name in ("call-log-week-47.pdf", "scan-of-slip.pdf", "locked-register.xlsx"):
        assert name not in evidence["text"], name


def test_BLD_B286_S_R2_left_3_an_answers_files_carry_where_their_checks_stand(
    db: Conn, cast: dict[str, Any]
) -> None:
    """A sent answer's files: the checked one opens, the one still being checked and the one that failed are listed
    with their `check` and no badge."""
    idea, kavya = cast["idea"], cast["kavya"]
    sent = asking.send_set(
        db, idea["idea_id"], cast["meera"]["id"],
        {"questions": [{"part": "evidence", "text": "Can you add the November returns count for branch R07?"}],
         "time_to_answer": "3d"},
        f.at(16, 9),
    )  # fmt: skip
    ok = _file(db, cast, "returns-R07.xlsx", "checked")
    checking = _file(db, cast, "returns-R08.xlsx", "checking")
    failed = _file(db, cast, "returns-R09.xlsx", "infected")
    asking.save_answer(
        db, sent["questions"][0]["id"], kavya["id"], "Here they are.", [ok, checking, failed], f.at(16, 10)
    )
    assert asking.send_answers(db, sent["id"], kavya["id"], f.at(16, 13))["sent"] == 1
    page = reads.reviewer_idea(db, idea["idea_id"], cast["meera"]["id"], NOW)
    answer = next(p for p in page["parts"] if p["part"] == "evidence")["questions"][0]["answer"]
    assert [(x["name"], x["check"], x["checked"]) for x in answer["files"]] == [
        ("returns-R07.xlsx", "checked", True),
        ("returns-R08.xlsx", "checking", False),
        ("returns-R09.xlsx", "failed", False),
    ]
    assert answer["files_removed"] is None
