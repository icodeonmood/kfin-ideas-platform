"""THROWAWAY, never merged (lane A): a name beside a folio in Hindi or in English digits, saved with the assistant off and
checked by it later, and the same name with no number in other texts of the idea. Made-up data."""

from __future__ import annotations

import os
import uuid
from typing import Any

import pytest

from hide import detect, hide_message, recheck
from onepc.context import open_text, seal_text
from tests.test_hide_store import hdb, idea, person

pytestmark = pytest.mark.stack
__all__ = ["hdb"]


def test_digits(hdb: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    db = hdb
    named: list[str] = []

    def gate(conn: Any, text: str, scope: str) -> detect.Gate:
        return detect.Gate(
            [detect.Found(s, e, "name", v, "gatekeeper") for v in named for s, e in detect.occurrences(text, v)],
            checked=True,
        )  # fmt: skip

    monkeypatch.setattr(detect, "gatekeeper_finds", gate)
    uid, code = person(db)
    other, _ = person(db)
    with open(os.environ["SEQ_OUT"], "w", encoding="utf-8") as out:
        for digits, folio in (("Hindi", "१२३४५६७/८९"), ("English", "1234567/89")):
            for quote in ([], ["Farhan"], ["Sunita Joshi"]):
                named[:] = []
                iid, ids = idea(db, code, shared=True, title="Forms come back"), {}
                by = {"earlier, the same person": uid, "earlier, somebody else": other, "with the folio": uid,
                      "later, the same person": uid, "later, somebody else": other}  # fmt: skip

                def save(s: str, text: str, iid: str = iid, ids: Any = ids, by: Any = by) -> None:
                    ids[s] = str(uuid.uuid4())
                    with db.transaction():
                        done = hide_message(db, iid, text, by=by[s], source="conversation", source_id=ids[s], gatekeeper=False)
                        db.execute(
                            "INSERT INTO conversation_entries (id, idea_uuid, type, author_user_id, text_encrypted) "
                            "VALUES (%s, %s, 'message', %s, %s)",
                            (ids[s], iid, by[s], seal_text("conversation_entries", "text_encrypted", ids[s], done.masked)),
                        )  # fmt: skip

                def copy(s: str, ids: Any = ids) -> str:
                    row = db.execute("SELECT text_encrypted FROM conversation_entries WHERE id = %s", (ids[s],)).fetchone()
                    return str(open_text("conversation_entries", "text_encrypted", ids[s], row["text_encrypted"]))

                slots = list(by)
                for s in slots[:2]:
                    save(s, "We told Sunita Joshi to wait a week.")
                save(slots[2], f"Folio {folio} is for Sunita Joshi and Farhan Qureshi.")
                out.write(f"== folio in {digits} digits, the assistant quotes {quote or 'nothing'}\n")
                out.write(f"   at the save, the text with the folio: {copy(slots[2])}\n")
                named[:] = quote
                recheck.run(db, {"idea_uuid": iid, "source": "conversation", "source_id": ids[slots[2]], "by": uid})
                for s in slots[3:]:
                    save(s, "We told Sunita Joshi to wait a week.")
                for s in slots:
                    out.write(f"   {s}: {copy(s)}\n")
