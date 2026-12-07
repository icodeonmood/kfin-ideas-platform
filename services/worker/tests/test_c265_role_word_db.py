"""BLD-C265 (L-HIDE.detect, non-negotiables 2 and 4) against a migrated test database: a name after a role word, with two
spaces, a line break, a tab or a non-breaking space inside it ("Customer Sunita\\nJoshi").

In every build since 8 November such a text was not saved at all, a file with it never finished its check, or the name
stayed readable and untagged. The rule on the words alone is in `test_c265_role_word_names.py`. Synthetic values only
(non-negotiable 11)."""

from __future__ import annotations

from typing import Any

import pytest

from attachments import files as F
from core.db import Conn
from hide import backfill, desk_hide, hide_message
from hide.core import details_for, scope_for
from hide.detect import mask
from pii.detect import Directory
from pii.tagger import tag_payload
from tests.desk_fixtures import clean_up_desk_rows  # noqa: F401 (autouse: removes the people and ideas)
from tests.test_1pc_files_db import _add, _row, cast, repo
from tests.test_c265_carry_db import MASKED, NAME, _alone, _english, _found, _store_english
from tests.test_hide_store import hdb, idea, made_up, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["cast", "hdb", "repo"]  # the fixtures, used by name

GAPS = pytest.mark.parametrize("gap", ["  ", "\n", "\t", " "], ids=["two spaces", "line", "tab", "nbsp"])


@GAPS
def test_bld_c265_a_name_with_a_gap_in_it_after_a_role_word_saves_and_is_hidden(hdb: Any, gap: str) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    phone = made_up()[2]
    _, out = message(db, iid, uid, f"Broker Aditya{gap}Khan called from {phone}.")
    assert out.masked == f"Broker {mask('name', 'Aditya Khan')} called from {mask('phone', phone)}."


@GAPS
def test_bld_c265_both_places_are_hidden_and_tagged_when_the_name_comes_again(hdb: Any, gap: str) -> None:
    """The second sentence has no detail of its own. The rules left the name there, as they did with one space, until the
    person's next save; since BLD-C269 the name hidden in the first sentence is hidden where the text says it again, whatever
    the gap in it. No model gets either."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    phone = made_up()[2]
    text = f"Customer Sunita{gap}Joshi called from {phone}. We told {NAME} to wait."
    _, out = message(db, iid, uid, text)
    assert out.masked == (
        f"Customer {MASKED} called from {mask('phone', phone)}. We told {mask('name', NAME)} to wait."
    )

    sent = str(tag_payload(db, scope_for(iid), {"text": text}, d=Directory().compile()).payload["text"])
    assert "Sunita" not in sent and "Joshi" not in sent
    assert sent.startswith("Customer [[PERSON_1]] called from ")
    assert sent.endswith(". We told [[PERSON_1]] to wait.")


@GAPS
def test_bld_c265_a_carried_name_with_a_gap_in_it_after_a_role_word_saves_and_is_hidden(
    hdb: Any, gap: str
) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _found(db, iid, uid, NAME)
    _, out = message(db, iid, uid, f"Customer Sunita{gap}Joshi called about the refund.", seq=2)
    assert out.masked == f"Customer {MASKED} called about the refund."


@GAPS
def test_bld_c265_a_file_with_such_a_name_finishes_its_check_with_the_detail_found(
    db: Conn, cast: dict[str, Any], gap: str
) -> None:
    """The text of a PDF often has line breaks inside names. The gatekeeper reads the file too (fake mode)."""
    data = f"Customer Sunita{gap}Joshi called from {made_up()[2]}.\n".encode()
    att = _add(db, cast["kavya"], data, "notes.md", idea_id=str(cast["idea"]["id"]))["id"]
    assert F.check(db, att) == "personal_data_found"
    checks = _row(db, att)["checks"]
    assert checks["gatekeeper"] == "ran"
    assert [c["kind"] for c in checks["found"]] == ["name", "phone"]


@GAPS
def test_bld_c265_the_stored_words_pass_gets_past_such_a_name(hdb: Any, gap: str) -> None:
    """One such text, or one such English copy, would have stopped the pass each time it ran."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    old, _ = message(db, iid, uid, f"Customer Sunita{gap}Joshi called about the refund.")
    after, _ = message(db, iid, uid, _alone(NAME), seq=2)
    _found(db, iid, uid, NAME, seq=3)
    _store_english(db, after, f"Folio ••••89 belongs to Customer Sunita{gap}Joshi.")

    backfill.run(db, {"ideas": [iid]})

    assert masked_message(db, old) == f"Customer {MASKED} called about the refund."
    assert masked_message(db, after) == _alone(MASKED)
    assert _english(db, after) == f"Folio ••••89 belongs to Customer {MASKED}."


@GAPS
def test_bld_c265_the_pass_hides_such_a_name_beside_one_the_desk_hid_after_the_save(
    hdb: Any, gap: str
) -> None:
    """The text saved with nothing hidden in it. The desk's hide then counts as a detail in its sentence, so the pass, or the
    person saving it again, reads the names there."""
    db = hdb
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True)
    other = "Meera Nair"
    text = f"Customer Sunita{gap}Joshi waits for {other}."
    mid, out = message(db, iid, uid, text)
    assert out.masked == text
    at = text.index(other)
    desk_hide(
        db, iid, source_kind="message", source_id=mid, start=at, end=at + len(other), by=reviewer, selected=other
    )  # fmt: skip
    assert masked_message(db, mid) == text.replace(other, mask("name", other))

    backfill.run(db, {"ideas": [iid]})

    hidden = f"Customer {MASKED} waits for {mask('name', other)}."
    assert masked_message(db, mid) == hidden
    assert len(details_for(db, iid, "message", mid)) == 2
    with db.transaction():
        assert hide_message(db, iid, text, by=uid, source_id=mid, gatekeeper=False).masked == hidden
