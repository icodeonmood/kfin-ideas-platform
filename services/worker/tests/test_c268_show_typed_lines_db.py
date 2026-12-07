"""BLD-C268 (L-HIDE.rules/6, C-HIDDEN.list/3) against a migrated test database: "Show it" on a detail in a line the person
typed by hand, and on one found by the pass after Send.

The list on Check it and on the edit page offers "Show it" for every detail hidden on the idea. For a message it puts the
person's words back in the copy others read. These cases press it for each of the other places a person's own line is
kept: the title, the summary, how often and who it affects; "My fix"; who would help; the same lines on the edit page; the
pass after Send; and a line masked because the name was found in another text. Each must read as typed after "Show it" and
masked again after "Hide it".

The press opens its own line and value and nothing else. So the rest of the file is what must stay masked: another value in
the line, a value the review desk hid, a line that has changed since, and, in a run of random presses, every other text
others read.

The gatekeeper is stood in for and finds nothing. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import datetime as dt
import random
from collections.abc import Callable
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from draft import store
from draft.store import Device, Owner
from hide import HideError, desk, desk_hide, detect, hide_again, show
from hide.detect import mask
from submit import check, edit, fix, helpers
from submit.config import DECLARATION_VERSION
from tests.test_1pc_l_sort_submit_db import NOW, _confirm, _idea, _submit, world
from tests.test_hide_store import made_up, made_up_name, masked_message, message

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


def _line_of(world: dict[str, Any], key: str) -> Any:
    """The title, the summary or how often, as the draft has it."""
    return _part(world, "often") if key == "often" else _part(world, "title")[key]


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

    _shown_then_hidden(world, _one(world, "edit"), lambda: _line_of(world, key), typed, masked)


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


@pytest.mark.parametrize(
    ("key", "source"), [("title", "part"), ("summary", "part"), ("often", "part"), ("how", "fix")]
)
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
        return _how(world) if source == "fix" else _line_of(world, key)

    _shown_then_hidden(world, _one(world, source), read, typed, masked)


# ---- only the line and the value it was pressed for ----------------------------------------------------------------


def _rows(world: dict[str, Any], kind: str, *sources: str) -> list[dict[str, Any]]:
    """The details of one kind, in the order of the person's list."""
    return [
        dict(r)
        for r in world["conn"]
        .execute(
            "SELECT * FROM hidden_details WHERE idea_uuid = %s AND kind = %s AND (%s OR source = ANY(%s)) "
            "ORDER BY created_at, span_start",
            (world["draft"], kind, not sources, list(sources)),
        )
        .fetchall()
    ]


def _state(world: dict[str, Any], hid: str) -> str:
    row = world["conn"].execute("SELECT state FROM hidden_details WHERE id = %s", (hid,)).fetchone()
    return str(row["state"])


def _refused(world: dict[str, Any], hid: str, status: int, code: str) -> None:
    """ "Show it" is refused and the detail stays hidden."""
    with pytest.raises(HideError) as no:
        show(world["conn"], world["draft"], hid, reason=REASON, by=world["p"]["asha"])
    assert (no.value.status, no.value.code) == (status, code)
    assert _state(world, hid) == "hidden"


@pytest.mark.parametrize("first", [0, 1])
def test_bld_c268_of_two_numbers_that_look_the_same_masked_the_one_pressed_is_shown(
    world: dict[str, Any], first: int
) -> None:
    pans = [made_up()[1], made_up()[1]]
    assert pans[0] != pans[1] and mask("pan", pans[0]) == mask("pan", pans[1])
    _type(world, "title", "PAN {} and PAN {} get a code".format(*pans))
    rows = _rows(world, "pan")
    assert len(rows) == 2
    seen = [mask("pan", p) for p in pans]
    show(world["conn"], world["draft"], str(rows[first]["id"]), reason=REASON, by=world["p"]["asha"])
    seen[first] = pans[first]
    assert _line_of(world, "title") == "PAN {} and PAN {} get a code".format(*seen)


def test_bld_c268_two_such_numbers_in_a_line_with_no_words_of_its_own_both_stay_hidden(
    world: dict[str, Any],
) -> None:
    """The check after Send masked the line, so nobody's typed words are kept for it and the masks can't be told apart."""
    pans = [made_up()[1], made_up()[1]]
    _send(world)
    world["conn"].execute(
        "UPDATE ideas SET title = %s WHERE id = %s",
        ("PAN {} and PAN {} get a code".format(*pans), world["draft"]),
    )
    check.run(world["conn"], world["draft"])
    masked = "PAN {} and PAN {} get a code".format(*(mask("pan", p) for p in pans))
    assert _idea(world)["title"] == masked
    for row in _rows(world, "pan"):
        _refused(world, str(row["id"]), 409, "cannot_show")
    assert _idea(world)["title"] == masked


@pytest.mark.parametrize("by_desk", [False, True], ids=["found elsewhere", "the desk hid it"])
def test_bld_c268_another_value_in_the_line_stays_masked(world: dict[str, Any], by_desk: bool) -> None:
    conn, name, pan = world["conn"], made_up_name(), made_up()[1]
    line = "PAN {} gets only a code. {} called twice."
    _type(world, "summary", line.format(pan, name))
    assert _line_of(world, "summary") == line.format(mask("pan", pan), name)
    if by_desk:
        text = f"We told {name} to wait a week."
        mid, _ = message(conn, world["draft"], world["p"]["asha"], text)
        _send(world)
        at = text.index(name)
        desk_hide(conn, world["draft"], source_kind="message", source_id=mid, start=at, end=at + len(name),
                  by=world["p"]["ravi"])  # fmt: skip
    else:
        with conn.transaction():
            desk._sweep(conn, world["draft"], name, "name", found_by="gatekeeper")
    assert _line_of(world, "summary") == line.format(mask("pan", pan), mask("name", name))

    (number,) = _rows(world, "pan", "edit")
    show(conn, world["draft"], str(number["id"]), reason=REASON, by=world["p"]["asha"])
    assert _line_of(world, "summary") == line.format(pan, mask("name", name))
    if by_desk:
        assert _idea(world)["summary"] == line.format(pan, mask("name", name))
        for row in _rows(world, "name", "part", "title"):
            _refused(world, str(row["id"]), 403, "forbidden")
    else:
        (swept,) = _rows(world, "name", "part")
        show(conn, world["draft"], str(swept["id"]), reason=REASON, by=world["p"]["asha"])
        assert _line_of(world, "summary") == line.format(pan, name)


def test_bld_c268_what_the_desk_hid_in_a_message_stays_hidden_in_a_typed_line(world: dict[str, Any]) -> None:
    """The desk hid the number in a message as a name; the rules found it in the title as a folio (BLD-C066, BLD-C267)."""
    conn, folio = world["conn"], made_up()[0]
    text = f"The statement for {folio} went out late."
    mid, _ = message(conn, world["draft"], world["p"]["asha"], text)
    _type(world, "title", f"Folio {folio} gets only a code")
    masked = f"Folio {mask('folio', folio)} gets only a code"
    (row,) = _rows(world, "folio", "edit")
    _send(world)
    at = text.index(folio)
    desk_hide(conn, world["draft"], source_kind="message", source_id=mid, start=at, end=at + len(folio),
              by=world["p"]["ravi"])  # fmt: skip
    _refused(world, str(row["id"]), 403, "forbidden")
    assert _line_of(world, "title") == _idea(world)["title"] == masked


@pytest.mark.parametrize("pressed", ["edit", "part"])
def test_bld_c268_a_name_typed_and_swept_in_one_line_is_shown_by_either_row(
    world: dict[str, Any], pressed: str
) -> None:
    conn, name, asha = world["conn"], made_up_name(), world["p"]["asha"]
    _type(world, "title", f"{name} waits")
    with conn.transaction():
        desk._sweep(conn, world["draft"], name, "name", found_by="gatekeeper")
    typed, masked = f"{name} waits for a refund", f"{mask('name', name)} waits for a refund"
    _type(world, "title", typed)
    assert _line_of(world, "title") == masked
    rows = _rows(world, "name")
    assert sorted(r["source"] for r in rows) == ["edit", "part"]
    (hid,) = [str(r["id"]) for r in rows if r["source"] == pressed]

    show(conn, world["draft"], hid, reason=REASON, by=asha)
    assert _line_of(world, "title") == typed
    assert [_state(world, str(r["id"])) for r in rows] == ["shown", "shown"]
    audited = {
        str(a["after"]["hidden_id"])
        for a in conn.execute(
            "SELECT after FROM audit_log WHERE entity = %s AND action = 'hide.shown'",
            (f"idea:{world['draft']}",),
        )
    }
    assert audited == {str(r["id"]) for r in rows}  # each with its own row: who, when and why
    hide_again(conn, world["draft"], hid, by=asha)
    assert _line_of(world, "title") == masked
    assert [_state(world, str(r["id"])) for r in rows] == ["hidden", "hidden"]


def test_bld_c268_a_line_that_has_changed_since_stays_hidden_and_as_it_is(world: dict[str, Any]) -> None:
    typed, _ = _line(made_up()[1])
    _type(world, "title", typed)
    hid = _one(world, "edit")
    ref = _send(world)
    body = {"declaration_version": DECLARATION_VERSION, "title": "The SMS gives only a code"}
    edit.save(world["conn"], ref, world["p"]["asha"], body, now=NOW + dt.timedelta(hours=1))
    _refused(world, hid, 409, "line_changed")
    assert _idea(world)["title"] == "The SMS gives only a code"


def test_bld_c268_a_detail_the_check_after_send_stored_before_this(world: dict[str, Any]) -> None:
    """Its id said nothing about the line then: it is the one place where its masked form stands."""
    typed, masked = _line(made_up()[1])
    _send(world)
    world["conn"].execute("UPDATE ideas SET summary = %s WHERE id = %s", (typed, world["draft"]))
    check.run(world["conn"], world["draft"])
    world["conn"].execute(
        "UPDATE hidden_details SET source_id = gen_random_uuid()::text WHERE idea_uuid = %s",
        (world["draft"],),
    )
    _shown_then_hidden(world, _one(world, "edit"), lambda: _idea(world)["summary"], typed, masked)


# ---- the list ------------------------------------------------------------------------------------------------------


def test_bld_c268_the_list_has_no_row_that_nobody_can_show(world: dict[str, Any]) -> None:
    """A sweep also masks copies that are nobody's line: a build's receipt, a saved version, why another idea is similar.
    Their rows stay, and keep hiding; the person's list has the message and the title."""
    conn, name, asha = world["conn"], made_up_name(), world["p"]["asha"]
    mid, _ = message(conn, world["draft"], asha, f"We told {name} to wait a week.")
    _type(world, "title", f"{name} waits")
    conn.execute(
        "INSERT INTO draft_runs (idea_uuid, state, receipt) VALUES (%s, 'done', %s)",
        (world["draft"], Jsonb([f"Title: {name} waits"])),
    )
    with conn.transaction():
        desk._sweep(conn, world["draft"], name, "name", found_by="gatekeeper")
    rows = _rows(world, "name")
    assert sorted(r["source"] for r in rows) == ["message", "part", "run"]
    assert name not in masked_message(conn, mid)
    theirs = {str(r["id"]) for r in rows if r["source"] != "run"}

    draft = store.view(conn, Owner(asha, world["c"]["asha"]), world["draft"], LAPTOP)
    assert {h["id"] for h in draft["hidden"]} == theirs
    ref = _send(world)
    page = edit.page(conn, ref, asha, now=NOW + dt.timedelta(hours=1))
    assert {h["id"] for h in page["hidden"]} == theirs


# ---- random presses ------------------------------------------------------------------------------------------------


def _all_others_read(world: dict[str, Any]) -> dict[str, str]:
    """Every line and message of the draft, as everyone but the person reads it."""
    conn, title = world["conn"], _part(world, "title")
    out = {
        "title": str(title["title"]),
        "summary": str(title["summary"]),
        "often": str(_part(world, "often")),
    }
    out |= {f"who.{i}": str(w) for i, w in enumerate(_part(world, "who"))}
    fixed = conn.execute("SELECT how FROM idea_fix WHERE idea_uuid = %s", (world["draft"],)).fetchone()
    out["how"] = str(fixed["how"]) if fixed else ""
    out["helpers"] = str(_idea(world)["helper_text"] or "")
    for m in conn.execute("SELECT id FROM idea_messages WHERE idea_uuid = %s", (world["draft"],)).fetchall():
        out[f"message.{m['id']}"] = masked_message(conn, str(m["id"]))
    return out


@pytest.mark.parametrize("seed", range(12))
def test_bld_c268_random_presses_open_one_line_and_one_value_and_hide_it_closes_every_one(
    world: dict[str, Any], seed: int
) -> None:
    rng = random.Random(seed)
    conn, draft, asha = world["conn"], world["draft"], world["p"]["asha"]
    pans = [made_up()[1], made_up()[1]]
    names = [made_up_name(), made_up_name()]
    values = [("pan", p) for p in pans] + [("name", n) for n in names]
    shapes = ("PAN {0} gets a code", "{1} waits", "PAN {0} gets a code. {1} called", "{1} has PAN {0}")

    def words() -> str:
        return rng.choice(shapes).format(rng.choice(pans), rng.choice(names))

    for n in range(rng.randint(1, 3)):
        message(conn, draft, asha, f"{words()}. {words()}.", seq=n + 1)
    for key in ("title", "summary", "often"):
        _type(world, key, words())
    _type(world, "who", ["Investors", words()])
    fix.put_draft(conn, draft, asha, {"how": f"Fix it so that {words()}"}, now=NOW)  # 20 characters at least
    helpers.put_draft(conn, draft, asha, {"picks": [], "text": words()}, now=NOW)
    for name in names:
        if rng.random() < 0.5:
            with conn.transaction():
                desk._sweep(conn, draft, name, "name", found_by="gatekeeper")

    real = {
        str(r["id"]): r for r in conn.execute("SELECT * FROM hidden_details WHERE idea_uuid = %s", (draft,))
    }
    shown = 0
    for _ in range(12):
        hid = rng.choice(sorted(real))
        kind, value = next(
            (k, v)
            for k, v in values
            if real[hid]["kind"] == k and desk._value_of(conn, draft, real[hid]) == v
        )
        before = _all_others_read(world)
        if _state(world, hid) == "shown":
            hide_again(conn, draft, hid, by=asha)
            after = _all_others_read(world)
            assert not [where for where, text in after.items() if value in text]
            assert {w: detect.mask_in(t, value, mask(kind, value))[0] for w, t in before.items()} == after
            continue
        try:
            show(conn, draft, hid, reason=REASON, by=asha)
        except HideError as no:
            assert no.code in ("line_changed", "cannot_show")
            assert _all_others_read(world) == before and _state(world, hid) == "hidden"
            continue
        after = _all_others_read(world)
        opened = [where for where in after if after[where] != before[where]]
        assert len(opened) <= 1  # none: its line shows the value already
        for where in opened:
            # Only masks of this value went, and at least one did. The text may show the value already in another
            # place, opened before by another row of the same value.
            assert after[where].count(value) > before[where].count(value)
            masked = mask(kind, value)
            assert (
                detect.mask_in(after[where], value, masked)[0]
                == detect.mask_in(before[where], value, masked)[0]
            )
            shown += 1
        assert any(value in text for text in after.values())
    assert shown  # it opened something, or the run says nothing
