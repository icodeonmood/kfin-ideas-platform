"""BLD-B298 against a migrated test database: a link the sharer added is a row on the review desk's and the Ones
Committee's page (S-R2.left/2). The row has the address as the desk may read it (masked), as plain text: it is never
opened or fetched (non-negotiable 8), so it has no "Open" and no green check. The Attached part counts it
(S-R2.left/3); Listen says "One link." and never the address (L-LISTEN/2); a merged idea's link shows under its
sharer (L-MERGE.effects/3); a draft answer's link stays the sharer's until the answer is sent; and the sharer's own
link row on S-06 has no "View", which opens files only. Synthetic people and ideas; `example.org` addresses only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from attachments import files as F
from core.db import Conn
from desk import asking, merging, reads
from tests import desk_fixtures as f
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes what the helpers made)

NOW = f.at(16, 13, 20)
HOST = "dashboards.example.org"
TYPED = f"https://{HOST}/refunds/today?pan=ABCPK1234F&view=branch"  # a PAN the rules mask (synthetic)
NAME = f"{HOST}/refunds/today"  # the link's name: host and path, no query (`link_name`)
NOTE = "You both found the same R07 calls in Hyderabad."


@pytest.fixture
def repo(company_repo: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    from core.config import get_settings

    monkeypatch.setenv("COMPANY_REPO_PATH", str(company_repo))
    get_settings.cache_clear()
    yield company_repo
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.fixture
def w(db: Conn, repo: Path) -> dict[str, Any]:
    kavya, ravi = f.person(db, "Kavya Menon"), f.person(db, "Ravi Nair")
    return {
        "kavya": kavya, "ravi": ravi,
        "meera": f.person(db, "Meera Iyer", roles=("reviewer",)),
        "anil": f.person(db, "Anil Rao", roles=("committee",)),
        "idea": f.idea(db, kavya, shared_at=f.at(14, 10)),
    }  # fmt: skip


def _link(db: Conn, who: dict[str, Any], *, url: str = TYPED, **target: str) -> str:
    return str(F.accept_link(db, user_id=who["id"], url=url, **target)["id"])


def _file(db: Conn, w: dict[str, Any]) -> None:
    db.execute(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, name, bytes, store_key, kind, file_state, pages) "
        "VALUES ('ATT-2026-000981', %s, %s, 'branch-call-log-nov.pdf', 143360, 'k', 'file', 'checked', 3)",
        (w["idea"]["id"], w["kavya"]["code"]),
    )


def _page(db: Conn, w: dict[str, Any], viewer: str = "meera") -> dict[str, Any]:
    return reads.reviewer_idea(db, w["idea"]["idea_id"], w[viewer]["id"], NOW)


def _attached(page: dict[str, Any]) -> str:
    return str(next(p["text"] for p in page["parts"] if p["name"] == "Attached"))


def test_S_R2_left_2_BLD_B298_a_link_is_a_row_with_its_masked_address_and_nothing_to_open(
    db: Conn, w: dict[str, Any]
) -> None:
    _file(db, w)
    att = _link(db, w["kavya"], idea_id=w["idea"]["idea_id"])
    arts = [a for a in _page(db, w)["artefacts"] if a["kind"] in ("file", "link")]
    assert [a["kind"] for a in arts] == ["file", "link"]
    link = arts[1]
    assert (link["id"], link["action"], link["checked"], link["check"]) == (att, "", False, None)
    assert link["line"] == "Attached by Kavya. External link."
    # The whole address as the desk may read it: the query stays (a dashboard often needs it), the PAN masked
    assert link["title"].startswith(f"https://{NAME}?") and "view=branch" in link["title"]
    assert "ABCPK1234F" not in link["title"] and "••••" in link["title"]


def test_S_R2_left_2_BLD_B298_the_typed_address_is_nowhere_on_the_desks_or_the_committees_page(
    db: Conn, w: dict[str, Any]
) -> None:
    _link(db, w["kavya"], idea_id=w["idea"]["idea_id"])
    for viewer in ("meera", "anil"):
        page = _page(db, w, viewer)
        assert [a["kind"] for a in page["artefacts"]].count("link") == 1
        assert "ABCPK1234F" not in json.dumps(page, default=str)


def test_S_R2_left_3_BLD_B298_the_attached_part_counts_files_and_links(db: Conn, w: dict[str, Any]) -> None:
    _link(db, w["kavya"], idea_id=w["idea"]["idea_id"])
    only = _attached(_page(db, w))
    assert only.startswith(f"One link: {NAME}.") and "Nothing attached" not in only
    _file(db, w)
    both = _attached(_page(db, w))
    assert both.startswith(f"One file: branch-call-log-nov.pdf. One link: {NAME}.")
    assert "ABCPK1234F" not in both


def test_L_LISTEN_2_BLD_B298_listen_says_one_link_and_never_the_address(db: Conn, w: dict[str, Any]) -> None:
    _link(db, w["kavya"], idea_id=w["idea"]["idea_id"])
    s = reads.listen_script(db, w["idea"]["idea_id"], w["meera"]["id"])
    evidence = {p["part"]: p["text"] for p in s["parts"]}["evidence"]
    assert evidence.startswith("One link.")
    said = json.dumps(s, default=str)
    assert HOST not in said and "refunds" not in said and "ABCPK1234F" not in said


def test_L_MERGE_effects_3_BLD_B298_a_merged_ideas_link_shows_under_its_sharer(
    db: Conn, w: dict[str, Any]
) -> None:
    ravis = f.idea(db, w["ravi"], title="Rejection SMS codes confuse investors", shared_at=f.at(15, 9))
    att = _link(db, w["ravi"], idea_id=ravis["idea_id"])
    merging.desk_merge(db, w["idea"]["idea_id"], w["meera"]["id"],
                       {"other_idea_id": ravis["idea_id"], "lead": "this", "note": NOTE}, f.at(16, 12))  # fmt: skip
    page = _page(db, w)
    ravi = next(c for c in page["contributions"] if c["idea_id"] == ravis["idea_id"])
    links = [a for a in ravi["files"] if a["kind"] == "link"]
    assert [(a["id"], a["line"], a["action"]) for a in links] == [
        (att, "Attached by Ravi. External link.", "")
    ]
    assert not [a for a in page["artefacts"] if a["kind"] == "link"]  # the lead's own rows stay the lead's
    assert "ABCPK1234F" not in json.dumps(page, default=str)


def test_S_R2_left_3_BLD_B298_an_answers_link_shows_once_the_answer_is_sent(
    db: Conn, w: dict[str, Any]
) -> None:
    idea, kavya = w["idea"], w["kavya"]
    sent = asking.send_set(
        db, idea["idea_id"], w["meera"]["id"],
        {"questions": [{"part": "evidence", "text": "Where do the branches see the refunds?"}], "time_to_answer": "3d"},
    )  # fmt: skip
    answer = asking.save_answer(db, sent["questions"][0]["id"], kavya["id"], "On this dashboard.")
    att = _link(db, kavya, answer_id=answer["id"])
    # a draft answer's link is the sharer's until the answer is sent
    assert not [a for a in _page(db, w)["artefacts"] if a.get("id") == att]

    asking.send_answers(db, sent["id"], kavya["id"], NOW)
    page = _page(db, w)
    rows = [a for a in page["artefacts"] if a.get("id") == att]
    assert [(a["kind"], a["line"], a["action"], a["checked"]) for a in rows] == [
        ("link", "Added with Kavya’s answers today.", "", False),
    ]
    on_answer = [x for p in page["parts"] for x in p["questions"] if x["answer"]]
    files = [g for x in on_answer for g in x["answer"]["files"] if g["id"] == att]
    assert [(g["kind"], g["checked"], g["check"]) for g in files] == [("link", False, None)]


def test_S_06_BLD_B298_the_sharers_own_link_row_has_no_view(db: Conn, w: dict[str, Any]) -> None:
    from ideapage import read
    from ideapage.sharer import _file as tile

    att = _link(db, w["kavya"], idea_id=w["idea"]["idea_id"])
    rows = [tile(r, w["kavya"]["code"]) for r in read.files(db, str(w["idea"]["id"])) if str(r["id"]) == att]
    assert [r["kind"] for r in rows] == ["link"]
    assert "view_url" not in rows[0]
