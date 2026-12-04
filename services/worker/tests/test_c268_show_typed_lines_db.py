"""BLD-C268 (L-HIDE.rules/6, C-HIDDEN.list/3) against a migrated test database: "Show it" on a detail in a line the person
typed by hand, and on one found by the pass after Send.

The list on Check it and on the edit page offers "Show it" for every detail hidden on the idea. For a message it puts the
person's words back in the copy others read. These cases press it for each of the other places a person's own line is
kept: the title, the summary, how often and who it affects; "My fix"; who would help; the same lines on the edit page; the
pass after Send; and a line masked because the name was found in another text. Each must read as typed after "Show it" and
masked again after "Hide it".

The gatekeeper is stood in for and finds nothing. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

import pytest

from draft import store
from draft.store import Device, Owner
from hide import desk, detect, hide_again, show
from hide.detect import mask
from submit import check, edit, fix, helpers
from submit.config import DECLARATION_VERSION
from tests.test_1pc_l_sort_submit_db import NOW, _confirm, _idea, _submit, world
from tests.test_hide_store import made_up, made_up_name

pytestmark = pytest.mark.stack

__all__ = ["world"]  # the fixture, used by name

LAPTOP = Device("laptop", "laptop-device-0268")
REASON = "made_up_example"


@pytest.fixture(autouse=True)
def _the_gatekeeper_finds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([], checked=True))


def _part(world: dict[str, Any], key: str) -> Any:
    row = (
        world["conn"]
        .execute("SELECT value FROM idea_parts WHERE idea_uuid = %s AND key = %s", (world["draft"], key))
        .fetchone()
    )
    return row["value"]


def _how(world: dict[str, Any]) -> str:
    row = world["conn"].execute("SELECT how FROM idea_fix WHERE idea_uuid = %s", (world["draft"],)).fetchone()
    return str(row["how"])


def _one(world: dict[str, Any], source: str) -> str:
    """The one hidden detail the person's list has from this source."""
    rows = (
        world["conn"]
        .execute(
            "SELECT id, state FROM hidden_details WHERE idea_uuid = %s AND source = %s",
            (world["draft"], source),
        )
        .fetchall()
    )
    assert [r["state"] for r in rows] == ["hidden"]
    return str(rows[0]["id"])


def _shown_then_hidden(
    world: dict[str, Any], hid: str, read: Callable[[], Any], typed: Any, masked: Any
) -> None:
    """The line reads masked, then as typed after "Show it", then masked again after "Hide it"."""
    conn, asha, draft = world["conn"], world["p"]["asha"], world["draft"]
    assert read() == masked
    assert show(conn, draft, hid, reason=REASON, by=asha)["state"] == "shown"
    assert read() == typed
    assert hide_again(conn, draft, hid, by=asha)["state"] == "hidden"
    assert read() == masked


def _type(world: dict[str, Any], key: str, value: Any) -> None:
    owner = Owner(world["p"]["asha"], world["c"]["asha"])
    store.set_part(world["conn"], owner, world["draft"], key, LAPTOP, {"value": value})


def _line(pan: str) -> tuple[str, str]:
    """A short line with a PAN in it, as typed and as others read it."""
    line = "SMS for PAN {} gives only a code"
    return line.format(pan), line.format(mask("pan", pan))


# ---- the draft -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["title", "summary", "often"])
def test_bld_c268_show_it_on_a_line_of_the_draft_typed_by_hand(world: dict[str, Any], key: str) -> None:
    typed, masked = _line(made_up()[1])
    _type(world, key, typed)

    def read() -> Any:
        return _part(world, "often") if key == "often" else _part(world, "title")[key]

    _shown_then_hidden(world, _one(world, "edit"), read, typed, masked)


def test_bld_c268_show_it_on_one_of_the_people_it_affects(world: dict[str, Any]) -> None:
    typed, masked = _line(made_up()[1])
    _type(world, "who", ["Investors", typed, "KFin teams"])
    _shown_then_hidden(
        world,
        _one(world, "edit"),
        lambda: _part(world, "who"),
        ["Investors", typed, "KFin teams"],
        ["Investors", masked, "KFin teams"],
    )


def test_bld_c268_show_it_on_my_fix(world: dict[str, Any]) -> None:
    typed, masked = _line(made_up()[1])
    fix.put_draft(world["conn"], world["draft"], world["p"]["asha"], {"how": typed}, now=NOW)
    _shown_then_hidden(world, _one(world, "edit"), lambda: _how(world), typed, masked)


def test_bld_c268_show_it_on_who_would_help(world: dict[str, Any]) -> None:
    typed, masked = _line(made_up()[1])
    helpers.put_draft(
        world["conn"], world["draft"], world["p"]["asha"], {"picks": [], "text": typed}, now=NOW
    )
    _shown_then_hidden(world, _one(world, "edit"), lambda: _idea(world)["helper_text"], typed, masked)


# ---- after Send ----------------------------------------------------------------------------------------------------


def _send(world: dict[str, Any]) -> str:
    _confirm(world)
    ref = str(_submit(world)[1]["ref"])
    return ref


@pytest.mark.parametrize("key", ["title", "summary", "often"])
def test_bld_c268_show_it_after_send_on_a_line_typed_in_the_draft(world: dict[str, Any], key: str) -> None:
    typed, masked = _line(made_up()[1])
    _type(world, key, typed)
    _send(world)
    check.run(world["conn"], world["draft"])
    _shown_then_hidden(world, _one(world, "edit"), lambda: _idea(world)[key], typed, masked)


@pytest.mark.parametrize("key", ["title", "summary", "often"])
def test_bld_c268_show_it_on_a_line_typed_on_the_edit_page(world: dict[str, Any], key: str) -> None:
    typed, masked = _line(made_up()[1])
    ref = _send(world)
    later = NOW + dt.timedelta(hours=1)
    body = {"declaration_version": DECLARATION_VERSION, key: typed}
    edit.save(world["conn"], ref, world["p"]["asha"], body, now=later)
    _shown_then_hidden(world, _one(world, "edit"), lambda: _idea(world)[key], typed, masked)


def test_bld_c268_show_it_on_my_fix_typed_on_the_edit_page(world: dict[str, Any]) -> None:
    typed, masked = _line(made_up()[1])
    ref = _send(world)
    later = NOW + dt.timedelta(hours=1)
    body = {"declaration_version": DECLARATION_VERSION, "fix": {"how": typed}}
    edit.save(world["conn"], ref, world["p"]["asha"], body, now=later)
    _shown_then_hidden(world, _one(world, "edit"), lambda: _how(world), typed, masked)


@pytest.mark.parametrize("key", ["title", "summary", "often"])
def test_bld_c268_show_it_on_a_detail_found_by_the_pass_after_send(world: dict[str, Any], key: str) -> None:
    typed, masked = _line(made_up()[1])
    _send(world)
    world["conn"].execute(
        f"UPDATE ideas SET {key} = %s WHERE id = %s",  # noqa: S608 (one of three fixed names)
        (typed, world["draft"]),
    )
    check.run(world["conn"], world["draft"])
    _shown_then_hidden(world, _one(world, "edit"), lambda: _idea(world)[key], typed, masked)


# ---- a line masked because the name was found in another text ------------------------------------------------------


@pytest.mark.parametrize(("key", "source"), [("title", "part"), ("often", "part"), ("how", "fix")])
def test_bld_c268_show_it_on_a_line_masked_for_a_name_found_elsewhere(
    world: dict[str, Any], key: str, source: str
) -> None:
    """The gatekeeper's later pass found the name in a message and masked it in every copy (`recheck` calls this sweep).
    Each copy has its own row in the person's list."""
    conn, name = world["conn"], made_up_name()
    typed, masked = f"{name} waits for a refund", f"{mask('name', name)} waits for a refund"
    if source == "fix":
        fix.put_draft(conn, world["draft"], world["p"]["asha"], {"how": typed}, now=NOW)
    else:
        _type(world, key, typed)
    with conn.transaction():
        desk._sweep(conn, world["draft"], name, "name", found_by="gatekeeper")

    def read() -> Any:
        if source == "fix":
            return _how(world)
        return _part(world, "often") if key == "often" else _part(world, "title")[key]

    _shown_then_hidden(world, _one(world, source), read, typed, masked)
