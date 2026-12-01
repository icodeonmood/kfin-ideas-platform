"""BLD-B289 (lane E's ruling on S-06's found-file words): on the sharer's idea page, a file with a customer detail
found gives the person who added it C-FILE.row's found line as `problem` (lane C's `problem_line`), on the idea's file
tiles (lane E's `ideapage.sharer._file`) and on an answer's files (`desk.asking._files`). Nobody else gets the line, a
file without a detail found has none, and nothing opens that did not before. Codes only, as the check stores them:
synthetic, no value (non-negotiable 11). Pure."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ideapage.sharer import _file

FOUND = "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it."
KAVYA, RAVI = "C-4F2A91", "C-7B3E05"


def _row(**over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "ATT-2026-000931", "kind": "file", "name": "returns-R07.pdf", "mime": "application/pdf", "bytes": 143_360,
        "pages": 3, "item_count": None, "file_state": "personal_data_found", "state": "clean", "link_scope": None,
        "hidden_note": None, "uploaded_by_code": KAVYA, "checks": {"found": [{"kind": "phone", "page": 2}]},
        "created_at": dt.datetime(2026, 11, 16, 5, 0, tzinfo=dt.UTC),
    }  # fmt: skip
    return {**row, **over}


def test_bld_b289_the_person_who_added_it_reads_the_found_line() -> None:
    tile = _file(_row(), KAVYA)
    assert tile["problem"] == FOUND
    assert tile["state"] == "personal_data_found"
    assert "view_url" not in tile  # S-06 opens only checked files, as before


def test_bld_b289_nobody_else_gets_it_and_a_file_without_a_detail_has_none() -> None:
    assert "problem" not in _file(_row(), RAVI)
    assert "problem" not in _file(_row(), None)
    assert "problem" not in _file(_row(file_state="checked", checks={"found": []}), KAVYA)
    assert "problem" not in _file(_row(file_state="checking", checks={}), KAVYA)
