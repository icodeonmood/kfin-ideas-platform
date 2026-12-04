"""BLD-C277 with BLD-B296 (DEC-107, L-HIDE.rules/7, non-negotiable 4): the part the assistant quotes from a name the rules hid
first is looked for in the idea's files too, in those already checked and in new ones. A database test: it runs in CI only
(BLD-A251). Synthetic people, files and values only (non-negotiable 11)."""
# ruff: noqa: F811 (`cast` is a fixture of another module: imported once, then named by each test that takes it)

from __future__ import annotations

from typing import Any

import pytest

from attachments import files as F
from core.db import Conn
from desk.store import CUSTOMER_DETAIL, closed_to_look, has_detail
from tests import files as make
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes the people and ideas)
from tests.test_1pc_files_db import _add, _row, cast, repo  # noqa: F401 (fixtures)
from tests.test_bld_b296_files_look_db import (
    CLOSED,
    OPEN,
    checked,
    file_details,
    only_these_looks,  # noqa: F401 (autouse)
    opens_for,
    run_look,
)
from tests.test_bld_c277_agreed_names_db import NAME, _beside, _recheck, said  # noqa: F401 (autouse)
from tests.test_hide_store import message

pytestmark = pytest.mark.stack


def _the_rules_hide_the_name(db: Conn, cast: dict[str, Any], name: str = NAME) -> tuple[str, str, str]:
    """In Kavya's message, with the assistant off. Returns the idea, Kavya and the message."""
    iid, uid = str(cast["idea"]["id"]), str(cast["kavya"]["id"])
    mid, out = message(db, iid, uid, _beside(name))
    assert not [w for w in name.split() if w in out.masked]
    return iid, uid, mid


@pytest.mark.parametrize(
    ("name", "quote", "line", "ends", "who"),
    [
        (NAME, "Joshi", "Joshi rang twice.", CUSTOMER_DETAIL, CLOSED),
        (NAME, "Joshi", "Sunita rang twice.", "checked", OPEN),
        # A name our tables don't know: a file is not read for it while only the rules found it (lane B's find).
        ("Kiran Raxqzv", "Kiran Raxqzv", "Kiran Raxqzv rang twice.", CUSTOMER_DETAIL, CLOSED),
        ("Kiran Raxqzv", "Mrs Kiran Raxqzv", "Kiran Raxqzv rang twice.", CUSTOMER_DETAIL, CLOSED),
    ],
)
def test_bld_c277_a_checked_file_is_read_again_for_the_quoted_part(
    db: Conn,
    cast: dict[str, Any],
    said: list[str],
    name: str,
    quote: str,
    line: str,
    ends: str,
    who: set[str],
) -> None:
    iid, uid, mid = _the_rules_hide_the_name(db, cast, name)
    att = checked(db, cast, line)
    assert opens_for(db, cast, att) == OPEN
    said.append(quote)
    _recheck(db, iid, uid, mid)
    assert closed_to_look(_row(db, att)) and opens_for(db, cast, att) == CLOSED
    run_look(db, att)
    row = _row(db, att)
    assert row["file_state"] == ends and has_detail(row) == (ends == CUSTOMER_DETAIL)
    assert opens_for(db, cast, att) == who
    assert file_details(db, att) == ([("name", "hidden", "gatekeeper")] if who == CLOSED else [])


@pytest.mark.parametrize(("adder", "purpose"), [("kavya", F.IDEA), ("meera", F.CONVERSATION)])
def test_bld_c277_a_new_file_and_its_name_are_read_for_the_quoted_part(
    db: Conn, cast: dict[str, Any], said: list[str], adder: str, purpose: str
) -> None:
    """The sharer's own file and a colleague's. The assistant quotes nothing from the file itself."""
    iid, uid, mid = _the_rules_hide_the_name(db, cast)
    said.append("Joshi")
    _recheck(db, iid, uid, mid)
    said.clear()
    att = str(
        _add(
            db,
            cast[adder],
            make.pdf(["Joshi rang twice."]),
            name="Joshi refund.pdf",
            idea_id=cast["idea"]["idea_id"],
            purpose=purpose,
        )["id"]
    )
    name = str(_row(db, att)["name"])
    assert "Joshi" not in name and name.endswith(" refund.pdf")
    assert F.check(db, att) == CUSTOMER_DETAIL and has_detail(_row(db, att))
