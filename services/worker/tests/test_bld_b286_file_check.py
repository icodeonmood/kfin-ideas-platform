"""DEC-144 (2), BLD-B286: `attachments.files.file_check`, the one reading of a listed file's checks that the desk's
rows (S-R2.left/2, S-R2.left/3) and the conversation's share. Pure: rows as dicts, no database."""

from __future__ import annotations

from typing import Any

import pytest

from attachments.files import CHECKING, FINAL_FAILED, file_check
from desk.store import CUSTOMER_DETAIL, DESK_SEES, FILES_CHECKED


@pytest.mark.parametrize("state", DESK_SEES)
def test_dec_144_2_bld_b286_a_file_the_desk_sees_is_checked(state: str) -> None:
    assert file_check({"file_state": state, "checks": {}}) == "checked"


def test_dec_144_2_bld_b286_the_desk_sees_list_is_the_checked_ones_and_a_found_detail() -> None:
    assert set(DESK_SEES) == {*FILES_CHECKED, CUSTOMER_DETAIL}


def test_dec_144_2_bld_b286_a_file_still_being_checked_is_checking_whatever_it_waits_on() -> None:
    assert file_check({"file_state": CHECKING, "checks": {}}) == "checking"
    assert file_check({"file_state": CHECKING, "checks": {"waiting_for": "gatekeeper"}}) == "checking"


@pytest.mark.parametrize("state", FINAL_FAILED)
def test_dec_144_2_bld_b286_a_final_failure_is_failed(state: str) -> None:
    assert file_check({"file_state": state, "checks": {}}) == "failed"


@pytest.mark.parametrize(
    ("row", "check"),
    [
        ({"file_state": None, "state": "clean", "checks": {"gatekeeper": True}}, "checked"),
        # DEC-127, BLD-B284: an old row clean on the patterns alone is listed with no badge and no other words
        ({"file_state": None, "state": "clean", "checks": {"gatekeeper": False}}, None),
        ({"file_state": None, "state": "clean", "checks": None}, None),
        ({"file_state": None, "state": "quarantine", "checks": {"gatekeeper": True}}, None),
    ],
)
def test_dec_144_2_bld_b286_an_old_pipeline_row_is_checked_only_when_the_gatekeeper_ran(
    row: dict[str, Any], check: str | None
) -> None:
    assert file_check(row) == check


@pytest.mark.parametrize("state", ["uploading", "removed", "anything_else"])
def test_dec_144_2_bld_b286_a_state_no_desk_list_shows_is_none(state: str) -> None:
    assert file_check({"file_state": state, "checks": {}}) is None
