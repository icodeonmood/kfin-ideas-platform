"""BLD-C261: the number a draft reply will carry (`as_of`), so Tell it can tell an older reply from a newer one.

`as_of` is how many transactions had finished when the read's snapshot was taken: the ids below the snapshot's `xmax`,
less the ones still running (`xip`). It is unusual, so here is why it can be trusted (design note v3, lane A passed it):

- an id that joins the count never leaves it, so the number never falls;
- a transaction that commits joins it, so every change a draft shows makes the number higher;
- two reads with the same number therefore saw the same data;
- a savepoint's id is never on the running list, so it counts as finished while it runs. No harm: its change shows
  only when the outer transaction commits, and that raises the number.

`xmax` alone is not enough: when a slow transaction commits after a faster, later one, `xmax` can stay the same.

Transaction ids are counted across the whole Postgres server, so the number also rises for writes elsewhere. It only
has to rise, never to count our own writes. A read that wants one number for everything it returns must run in one
`REPEATABLE READ` snapshot, outside any transaction that has written (it would count its own uncommitted change).

Step 1 of BLD-C261 added the number and proved it in CI. Step 3 puts it on every draft read (`store.view`,
`store.live`), each one snapshot (`one_snapshot`), and on the replies to "Show it" and "Hide it" (`AS_OF_VALUE`, read in
one statement with the detail, after the change has committed)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from psycopg import pq

from core.db import Conn

AS_OF_VALUE = (
    "(SELECT pg_snapshot_xmax(s)::text::bigint - (SELECT count(*) FROM pg_snapshot_xip(s)) "
    "FROM pg_current_snapshot() s)"
)  # a value for any statement's select list: the number for that statement's snapshot
AS_OF = f"SELECT {AS_OF_VALUE} AS as_of"


def as_of(conn: Conn) -> int:
    """The number for the snapshot this statement reads with: the transaction's own in `REPEATABLE READ`."""
    row = conn.execute(AS_OF).fetchone()
    assert row is not None
    return int(row["as_of"])


def outside_a_transaction(conn: Conn) -> None:
    """A draft read starts only on a connection with no transaction open, before it writes anything itself."""
    if conn.info.transaction_status != pq.TransactionStatus.IDLE:
        raise RuntimeError("draft_read_in_open_transaction")


@contextmanager
def one_snapshot(conn: Conn) -> Iterator[None]:
    """Every query inside reads the same data, and `as_of` gives its number: one `REPEATABLE READ, READ ONLY`
    transaction. Refused inside an open transaction: a read there can see its own uncommitted change, which a read
    elsewhere cannot, under the same number."""
    outside_a_transaction(conn)
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield
