"""Throwaway (never merged): how long the one-time job of BLD-C264 takes when many copies change. It ends by raising the
time, so the CI log shows it. Synthetic values only."""

from __future__ import annotations

import time
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from hide import rehidden, show
from tests.test_c264_chosen_db import _detail_id, _match, _old_hide_it, _ref
from tests.test_hide_store import hdb, idea, made_up, made_up_name, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]

IDEAS = 100


def test_zz_c264_timing_of_the_job_with_many_changed_copies(hdb: Any) -> None:
    db = hdb
    ids: list[str] = []
    _, near_code = person(db)
    for _ in range(IDEAS):
        name = made_up_name()
        uid, code = person(db)
        iid = idea(db, code, shared=True, title=f"Refunds for {name} are late")
        mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} belongs to {name}. The form came back twice.")
        for seq in range(2, 8):
            message(db, iid, uid, f"The branch called again about the form, time {seq}.", seq=seq)
        hid = _detail_id(db, iid, mid)
        show(db, iid, hid, reason="made_up_example", by=uid)
        db.execute(
            "UPDATE ideas SET summary = %s, often = %s, helper_text = %s WHERE id = %s",
            (f"{name} waits three weeks.", f"Each time {name} calls", f"Someone who knows {name}", iid),
        )
        for key in ("often", "who", "area"):
            db.execute(
                "INSERT INTO idea_parts (idea_uuid, key, state, value, source_quote) VALUES (%s, %s, 'filled', %s, %s)",
                (iid, key, Jsonb(f"{name} calls"), f"belongs to {name}"),
            )
        for _ in range(3):
            near = idea(db, near_code)
            db.execute(
                "INSERT INTO idea_parts (idea_uuid, key, state, value) VALUES (%s, 'similar', 'filled', %s)",
                (near, Jsonb([_match(_ref(db, iid), f"Refunds for {name} are late")])),
            )
        _old_hide_it(db, iid, mid, hid, uid)
        ids.append(iid)
    started = time.monotonic()
    out = rehidden.run(db, {"ideas": ids})
    first = time.monotonic() - started
    started = time.monotonic()
    again = rehidden.run(db, {"ideas": ids})
    raise AssertionError(
        f"TIMING {first:.1f} s for {out}; again {time.monotonic() - started:.1f} s for {again}"
    )
