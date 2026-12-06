"""BLD-C261 step 1 against a migrated test database: the number a draft reply will carry (`draft.snapshot.as_of`).

The design note (v3, lane A passed it) rests on four facts about Postgres. If any of these fails, the design goes back
to the note before anything else is built:

- the number rises after each kind of write a draft shows;
- it rises when a slow transaction commits after a later one (where `xmax` alone can stay the same);
- it rises when a transaction whose write was in a savepoint commits, and that write does not show before then;
- a commit in the middle of a `REPEATABLE READ` read stays out of that read, number and data alike.

No reply carries the number yet, and nothing here changes what a screen shows. Transaction ids are counted across the
whole server, which the stack's other services also write to, so these tests only ever ask that the number rises,
or stays the same inside one snapshot. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from core.db import Conn, connect
from draft import store
from draft.snapshot import as_of
from draft.store import Device, Owner
from hide import desk, detect
from submit import fix, helpers
from tests import helpers as db_helpers
from tests.test_1pc_l_sort_submit_db import NOW, world
from tests.test_hide_store import made_up_name, message

pytestmark = pytest.mark.stack

__all__ = ["world"]  # the fixture, used by name

LAPTOP = Device("laptop", "laptop-device-0261")


@pytest.fixture(autouse=True)
def _the_gatekeeper_finds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([], checked=True))


@pytest.fixture
def other(test_database: str) -> Iterator[Callable[[], Conn]]:
    """More connections to the same database, each its own session: another request, another device."""
    opened: list[Conn] = []

    def open_one() -> Conn:
        conn = connect(db_helpers.db_url(test_database), autocommit=True)
        opened.append(conn)
        return conn

    yield open_one
    for conn in opened:
        conn.close()


def _owner(world: dict[str, Any]) -> Owner:
    return Owner(world["p"]["asha"], world["c"]["asha"])


def _step(conn: Conn, draft: str) -> str:
    row = conn.execute("SELECT step FROM ideas WHERE id = %s", (draft,)).fetchone()
    assert row is not None
    return str(row["step"])


def _with_id(conn: Conn) -> None:
    """The transaction takes its id now, as its first write would."""
    conn.execute("SELECT pg_current_xact_id()")


# ---- each kind of write a draft shows ------------------------------------------------------------------------------


def _a_message(world: dict[str, Any]) -> None:
    message(
        world["conn"], world["draft"], world["p"]["asha"], "Investors call the branch about a late statement."
    )


def _a_part(world: dict[str, Any]) -> None:
    store.set_part(
        world["conn"], _owner(world), world["draft"], "often", LAPTOP, {"value": "About 30 calls a week"}
    )


def _the_fix(world: dict[str, Any]) -> None:
    how = "Send the statement on the first working day of the month."
    fix.put_draft(world["conn"], world["draft"], world["p"]["asha"], {"how": how}, now=NOW)


def _who_would_help(world: dict[str, Any]) -> None:
    helpers.put_draft(
        world["conn"], world["draft"], world["p"]["asha"], {"picks": [], "text": "The branch team"}, now=NOW
    )


def _the_step(world: dict[str, Any]) -> None:
    store.save_step(world["conn"], _owner(world), world["draft"], LAPTOP, "check:1")


def _a_hidden_detail(world: dict[str, Any]) -> None:
    with world["conn"].transaction():
        desk._sweep(world["conn"], world["draft"], world["name"], "name", found_by="gatekeeper")


def _a_build(world: dict[str, Any]) -> None:
    world["conn"].execute(
        "INSERT INTO draft_runs (idea_uuid, state, receipt) VALUES (%s, 'done', %s)",
        (world["draft"], Jsonb(["Drafted a title"])),
    )


WRITES: dict[str, Callable[[dict[str, Any]], None]] = {
    "a message": _a_message,
    "a part": _a_part,
    "the fix": _the_fix,
    "who would help": _who_would_help,
    "the step": _the_step,
    "a hidden detail": _a_hidden_detail,
    "a build": _a_build,
}


@pytest.mark.parametrize("write", list(WRITES))
def test_bld_c261_as_of_rises_after_each_kind_of_write_a_draft_shows(
    world: dict[str, Any], other: Callable[[], Conn], write: str
) -> None:
    name = made_up_name()
    store.set_part(world["conn"], _owner(world), world["draft"], "title", LAPTOP, {"value": f"{name} waits"})
    reader = other()
    before = as_of(reader)
    WRITES[write]({**world, "name": name})
    assert as_of(reader) > before


# ---- a slow transaction, a savepoint ---------------------------------------------------------------------------------


def test_bld_c261_as_of_rises_when_a_slow_transaction_commits_after_a_later_one(
    world: dict[str, Any], other: Callable[[], Conn]
) -> None:
    """The slow one takes the lower id. When the later one commits first, `xmax` moves past both; when the slow one
    commits after it, `xmax` can stay where it is. The count of ids still running moves, so the number rises."""
    slow, later, reader = other(), other(), other()
    with slow.transaction():
        _with_id(slow)
        with later.transaction():
            _with_id(later)
        between = as_of(reader)
    assert as_of(reader) > between


def test_bld_c261_a_write_in_a_savepoint_shows_only_when_its_transaction_commits_and_the_number_rises_then(
    world: dict[str, Any], other: Callable[[], Conn]
) -> None:
    """The savepoint's own id is never on the running list. Its write is the transaction's first, so the transaction
    takes its id in the same moment, and that one is on the list until it commits."""
    writer, reader = other(), other()
    draft, was = world["draft"], _step(world["conn"], world["draft"])
    with writer.transaction():
        with writer.transaction():  # a savepoint
            writer.execute("UPDATE ideas SET step = 'check:2' WHERE id = %s", (draft,))
        released = as_of(reader)
        assert _step(reader, draft) == was
    assert as_of(reader) > released
    assert _step(reader, draft) == "check:2"


# ---- one snapshot ----------------------------------------------------------------------------------------------------


def test_bld_c261_a_commit_in_the_middle_of_a_repeatable_read_stays_out_of_it(
    world: dict[str, Any], other: Callable[[], Conn]
) -> None:
    """How `store.view` and `store.live` will read: one `REPEATABLE READ, READ ONLY` snapshot for the number and the
    draft. A change committed while it reads is in neither, and is in the next read."""
    reader, writer = other(), other()
    draft, was = world["draft"], _step(world["conn"], world["draft"])
    with reader.transaction():
        reader.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        first = (as_of(reader), _step(reader, draft))
        writer.execute("UPDATE ideas SET step = 'check:3' WHERE id = %s", (draft,))
        assert (as_of(reader), _step(reader, draft)) == first == (first[0], was)
    assert as_of(reader) > first[0]
    assert _step(reader, draft) == "check:3"


def test_bld_c261_in_read_committed_each_statement_has_its_own_number(
    world: dict[str, Any], other: Callable[[], Conn]
) -> None:
    """Why one snapshot is needed: today's reads run statement by statement, so one reply can mix an older part of the
    draft with a newer one, and the number would be the newer one's."""
    reader, writer = other(), other()
    draft = world["draft"]
    with reader.transaction():
        first = (as_of(reader), _step(reader, draft))
        writer.execute("UPDATE ideas SET step = 'check:4' WHERE id = %s", (draft,))
        second = (as_of(reader), _step(reader, draft))
    assert second[0] > first[0]
    assert second[1] == "check:4" != first[1]
