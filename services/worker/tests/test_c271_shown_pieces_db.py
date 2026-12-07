"""BLD-C271 (L-HIDE.rules/1, DEC-103, the limit (c) of BLD-C270) against a migrated test database: a person who shows both
pieces of a name keeps it shown. "Sunita" and "Joshi" were found apart (the assistant quoted "Joshi", the rules hid
"Sunita" as the rest of the name) and the person showed each. The stored-words pass, or a save with the assistant off
and a folio in the sentence, then found "Sunita Joshi" whole, as a value of its own: a save hid it whole again, and the
pass hid "Joshi" again beside the shown "Sunita" (the copy masks what is left of a value after a shown part). Now a
name whose words all stand in parts the person shows here, two or more of them, stays shown. The desk's value keeps
today's way: it never shows (BLD-C267).

The gatekeeper is stood in for: it quotes the surname. Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from hide import backfill, core, desk_hide, detect, hide_message, recheck, show
from hide.core import details_for
from hide.detect import mask
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name


@pytest.fixture(autouse=True)
def _the_gatekeeper_quotes_the_surname(monkeypatch: pytest.MonkeyPatch) -> None:
    def quotes(conn: Any, text: str, scope: str) -> detect.Gate:
        found = [
            detect.Found(s, e, "name", "Joshi", "gatekeeper") for s, e in detect.occurrences(text, "Joshi")
        ]
        return detect.Gate(found, checked=True)

    monkeypatch.setattr(detect, "gatekeeper_finds", quotes)


def _rows(db: Any, iid: str, mid: str) -> list[tuple[str, str, str]]:
    return sorted((d["kind"], d["found_by"], d["state"]) for d in details_for(db, iid, "message", mid))


def _both_pieces_shown(db: Any) -> tuple[str, str, str, str]:
    """A message whose name was found in two pieces, both shown by the person who typed it."""
    folio = made_up()[0]
    words = f"We told Sunita Joshi folio {folio} to wait a week."
    uid, code = person(db)
    iid = idea(db, code, shared=True)
    mid, out = message(db, iid, uid, words, gatekeeper=True)
    assert (
        out.masked
        == f"We told {mask('name', 'Sunita')} {mask('name', 'Joshi')} folio {mask('folio', folio)} to wait a week."
    )
    for d in details_for(db, iid, "message", mid):
        if d["kind"] == "name":
            show(db, iid, str(d["id"]), reason="made_up_example", by=uid)
    shown = f"We told Sunita Joshi folio {mask('folio', folio)} to wait a week."
    assert masked_message(db, mid) == shown
    return uid, iid, mid, words


SHOWN_ROWS = [("folio", "patterns", "hidden"), ("name", "gatekeeper", "shown"), ("name", "patterns", "shown")]


def test_bld_c271_the_names_pass_leaves_a_name_whose_two_pieces_the_person_shows(hdb: Any) -> None:
    db = hdb
    _, iid, mid, _ = _both_pieces_shown(db)
    before = masked_message(db, mid)
    backfill.run(db, {"ideas": [iid]})
    assert masked_message(db, mid) == before
    assert _rows(db, iid, mid) == SHOWN_ROWS


def test_bld_c271_a_save_with_the_assistant_off_leaves_a_name_whose_two_pieces_the_person_shows(
    hdb: Any,
) -> None:
    """Lane B's case (BLD-C270, limit (c)): a folio stands in the sentence, so the rules find the name whole."""
    db = hdb
    uid, iid, mid, words = _both_pieces_shown(db)
    before = masked_message(db, mid)
    with db.transaction():
        out = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert out.masked == before
    assert _rows(db, iid, mid) == SHOWN_ROWS


def test_bld_c271_the_re_check_leaves_it_too(hdb: Any) -> None:
    """With the assistant on it quotes "Joshi" again, and the name is found in the same two pieces, both shown."""
    db = hdb
    uid, iid, mid, _ = _both_pieces_shown(db)
    before = masked_message(db, mid)
    recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": uid})
    assert masked_message(db, mid) == before
    assert _rows(db, iid, mid) == SHOWN_ROWS


def test_bld_c271_a_name_with_a_piece_the_person_does_not_show_is_hidden_as_before(hdb: Any) -> None:
    """The rule takes only a name all of whose words the person shows. "Sunita Joshi Verma", with "Verma" typed after the
    two shown pieces, is a new name of three words and is hidden whole, as before."""
    db = hdb
    uid, iid, mid, words = _both_pieces_shown(db)
    longer = words.replace("Sunita Joshi", "Sunita Joshi Verma")
    with db.transaction():
        out = hide_message(db, iid, longer, by=uid, source_id=mid, gatekeeper=False)
    assert "Sunita" not in out.masked and "Joshi" not in out.masked and "Verma" not in out.masked


def test_bld_c271_a_name_an_earlier_pass_hid_over_the_shown_pieces_reads_as_shown_at_the_next_save(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server that ran the pass before this one (r9) added "Sunita Joshi" whole over the two pieces the person shows, and
    the copy others read hid "Joshi" again. The pass only adds, so this one leaves that row; the person's next save of the
    text reads the name as they show it."""
    db = hdb
    uid, iid, mid, words = _both_pieces_shown(db)
    shown = masked_message(db, mid)
    with monkeypatch.context() as r9:  # the rules as they were: the whole name is a find like any other
        r9.setattr(core, "_of_shown_parts", lambda *_: False, raising=False)
        backfill.run(db, {"ideas": [iid]})
    hidden = masked_message(db, mid)
    assert hidden != shown and "Joshi" not in hidden
    backfill.run(db, {"ideas": [iid]})
    assert masked_message(db, mid) == hidden
    with db.transaction():
        out = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert out.masked == shown
    assert _rows(db, iid, mid) == SHOWN_ROWS


def test_bld_c271_the_desks_value_made_of_the_two_shown_pieces_never_reads_whole(hdb: Any) -> None:
    """Lane B's case: the desk hides "Sunita Joshi" in another text of the idea, where it is not shown, and its sweep reads
    this text again. The desk's value never reads whole here (BLD-C267, non-negotiable 4), at the sweep or at the
    person's next save with the assistant off: only a name that is not the desk's stays shown in the person's pieces."""
    db = hdb
    uid, iid, mid, words = _both_pieces_shown(db)
    desk, _ = person(db)
    second, _ = message(db, iid, uid, "Sunita Joshi rang the branch.", seq=2)
    at = masked_message(db, second).index("Sunita Joshi")
    desk_hide(
        db, iid, source_kind="message", source_id=second, start=at, end=at + len("Sunita Joshi"), by=desk
    )
    swept = masked_message(db, mid)
    assert detect.value_places(swept, "Sunita Joshi") == [] and "Joshi" not in swept
    with db.transaction():
        out = hide_message(db, iid, words, by=uid, source_id=mid, gatekeeper=False)
    assert detect.value_places(out.masked, "Sunita Joshi") == [] and "Joshi" not in out.masked
