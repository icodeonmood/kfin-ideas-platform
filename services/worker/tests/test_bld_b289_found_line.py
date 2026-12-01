"""BLD-B289 (lane E's ruling on S-06's found-file words): on the sharer's idea page, a file with a customer detail
found gives the person who added it C-FILE.row's found line as `problem` (lane C's `problem_line`), on the idea's file
tiles (lane E's `ideapage.sharer._file`) and on an answer's files (`desk.asking._files`). Nobody else gets the line, a
file without a detail found has none, and nothing opens that did not before. Codes only, as the check stores them:
synthetic, no value (non-negotiable 11). Pure."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

from hide.files import FOUND_WHO, FileFinds, found_line
from ideapage.sharer import _file

FOUND = "Found a phone number on page 2. Only you, the review desk and the Ones Committee can open it."
KAVYA, RAVI = "CTR-4f2a91", "CTR-7b3e05"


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


def test_bld_b289_with_no_kinds_kept_the_person_who_added_it_reads_the_second_sentence() -> None:
    assert _file(_row(checks={}), KAVYA)["problem"] == FOUND_WHO
    assert "problem" not in _file(
        _row(checks={}), RAVI
    )  # nobody else, ever: only the worker knows who added it


def test_bld_b289_one_source_for_the_second_sentence() -> None:
    """Lane C's `FOUND_WHO` ends the found line and is Check it's `CHECK_COPY.proof.found`, word for word."""
    assert found_line(FileFinds.from_codes([{"kind": "phone", "page": 2}])) == FOUND
    copy = (Path(__file__).resolve().parents[3] / "apps/web/src/app/share/[id]/check/copy.ts").read_text()
    m = re.search(r'\n\s*found: "([^"]+)",', copy)
    assert m is not None and m.group(1) == FOUND_WHO
