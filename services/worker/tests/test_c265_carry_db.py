"""BLD-C265 (L-HIDE.detect, L-HIDE.rules/2) against a migrated test database: a value hidden in one of a person's texts on
an idea is hidden in their next texts on it, with the assistant on or off.

Before, a name was hidden only beside a folio or another detail in its sentence. Typed alone in the next message it stayed
readable, and after BLD-C264 that undid "Hide it": the person typed the name again, or saved a title or a fix sheet that was
open before, and the name was back.

- What a person chose to hide carries always. What only the rules found carries when it is a given name and a surname in our
  tables (`test_c265_carried_names.py`).
- Only into that person's own texts on that idea: a mask in a colleague's text would tell them the name is a customer's here.
- The person's latest choice holds. The desk's and the gatekeeper's values work as before.
- A found name that carries is still only found: it never counts as chosen (BLD-C264's rule for copies).

The gatekeeper is stood in for and finds nothing, so only the rules and the choices are at work. Synthetic values only
(non-negotiable 11)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

import pytest
from psycopg.types.json import Jsonb

from attachments.files import _next_id
from core import killswitch
from draft import store
from draft.store import Device, Owner
from hide import (
    backfill,
    desk,
    desk_hide,
    detect,
    hide_again,
    hide_message,
    hide_text,
    recheck,
    rehidden,
    show,
)
from hide import core as hide_core
from hide import files as hide_files
from hide.core import VAULT_TYPE, details_for, scope_for
from hide.detect import mask
from onepc.context import open_text, seal_text
from pii import vault
from submit import check, fix
from tests import helpers
from tests.test_hide_store import (
    answer,
    conversation,
    hdb,
    idea,
    made_up,
    made_up_name,
    masked_in,
    masked_message,
    message,
    person,
)

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name

LAPTOP = Device("laptop", "laptop-device-0265")
REASON = "made_up_example"
NAME = "Sunita Joshi"  # a given name and a surname in our tables
MASKED = mask("name", NAME)


@pytest.fixture(autouse=True)
def _the_gatekeeper_finds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([], checked=True))


def _beside(name: str) -> str:
    """The name beside a folio, so the rules hide it here."""
    return f"Folio {made_up()[0]} belongs to {name}. The form came back twice."


def _alone(name: str) -> str:
    """The name with nothing else to hide near it."""
    return f"We told {name} to wait a week."


def _detail(db: Any, iid: str, source_id: str, kind: str = "name") -> dict[str, Any]:
    rows = [d for d in details_for(db, iid, "message", source_id) if d["kind"] == kind]
    assert len(rows) == 1, (kind, len(rows))
    return rows[0]


def _found(db: Any, iid: str, uid: str, name: str, seq: int = 1) -> str:
    """The rules hide the name in a message; nobody presses anything."""
    mid, _ = message(db, iid, uid, _beside(name), seq=seq)
    assert name not in masked_message(db, mid)
    return mid


def _chosen(db: Any, iid: str, uid: str, name: str, seq: int = 1) -> tuple[str, str]:
    """ "Show it", then "Hide it": the person's own choice. Returns the message's id and the detail's."""
    mid = _found(db, iid, uid, name, seq)
    hid = str(_detail(db, iid, mid)["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    hide_again(db, iid, hid, by=uid)
    assert name not in masked_message(db, mid)
    return mid, hid


def _typed_again(db: Any, iid: str, uid: str, mid: str, text: str) -> str:
    """The same message saved with these words. Returns the copy others read."""
    with db.transaction():
        return str(hide_message(db, iid, text, by=uid, source_id=mid, gatekeeper=False).masked)


def _chosen_values(db: Any, iid: str) -> dict[str, bool]:
    return {v.value: v.chosen for v in desk.hidden_now(db, iid).values}


def _assistant_off(db: Any) -> None:
    db.execute("UPDATE kill_switches SET state = 'off' WHERE name = 'ai.all'")
    killswitch.clear_cache()


# ---- what a person chose to hide ---------------------------------------------------------------------------------


def test_bld_c265_hide_it_holds_in_every_text_the_person_types_next_on_their_draft(hdb: Any) -> None:
    """The r9 condition, with the assistant off: the name typed again in a message, a title and a summary typed while it
    was shown and saved after, and a fix sheet opened before "Hide it" and saved after."""
    db = hdb
    _assistant_off(db)
    name = made_up_name()
    uid, code = person(db)
    owner = Owner(uid, code)
    iid, _ = store.create(db, owner, LAPTOP, text=_beside(name))
    mid = str(db.execute("SELECT id FROM idea_messages WHERE idea_uuid = %s", (iid,)).fetchone()["id"])
    hid = str(_detail(db, iid, mid)["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    hide_again(db, iid, hid, by=uid)

    second, _ = store.add_message(db, owner, iid, LAPTOP, text=_alone(name))
    store.set_part(db, owner, iid, "title", LAPTOP, {"value": f"{name} still waits for a refund"})
    store.set_part(db, owner, iid, "summary", LAPTOP, {"value": f"The branch calls {name} each week"})
    how = f"Tell {name} the reason in plain words in the SMS, so the branch is not called again."
    sheet = fix.put_draft(db, iid, uid, {"how": how}, now=dt.datetime.now(dt.UTC))

    masked = mask("name", name)
    assert masked_message(db, second) == _alone(masked)
    assert sheet["how"] == how.replace(name, masked)
    assert {f: helpers.tables_containing(db, f) for f in (name, name.lower(), name.upper())} == {
        name: [], name.lower(): [], name.upper(): [],
    }  # fmt: skip


def test_bld_c265_hide_it_holds_in_the_persons_answer_and_conversation_message(hdb: Any) -> None:
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True)
    _chosen(db, iid, uid, name)
    assert answer(db, iid, reviewer, uid, code, _alone(name))[2].masked == _alone(mask("name", name))
    assert conversation(db, iid, uid, _alone(name))[1].masked == _alone(mask("name", name))


def test_bld_c265_a_number_the_person_chose_to_hide_holds_where_the_rules_would_leave_it(hdb: Any) -> None:
    db = hdb
    folio = made_up()[0]
    uid, code = person(db)
    iid = idea(db, code)
    mid, _ = message(db, iid, uid, f"Folio {folio} was redeemed late.")
    hid = str(_detail(db, iid, mid, "folio")["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    hide_again(db, iid, hid, by=uid)
    _, out = message(db, iid, uid, f"The statement for {folio} came twice.", seq=2)  # no word "folio" near it
    assert out.masked == f"The statement for {mask('folio', folio)} came twice."


def test_bld_c265_one_word_the_person_chose_to_hide_leaves_the_ordinary_word_alone(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _chosen(db, iid, uid, "Asha")
    assert (
        message(db, iid, uid, "Asha called again.", seq=2)[1].masked
        == f"{mask('name', 'Asha')} called again."
    )
    assert message(db, iid, uid, "ASHA called again.", seq=3)[1].hidden_count == 1
    hindi = "mujhe asha hai ki refund aayega"
    assert message(db, iid, uid, hindi, seq=4)[1].masked == hindi


@pytest.mark.parametrize(
    ("typed_first", "chosen_as", "hindi_hidden"), [("Asha", "asha", True), ("asha", "Asha", False)]
)
def test_bld_c265_the_form_that_counts_is_the_one_chosen_not_the_one_typed_first(
    hdb: Any, typed_first: str, chosen_as: str, hindi_hidden: bool
) -> None:
    """The vault keeps one entry for "Asha" and "asha", in the form typed first."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    vault.assign(db, scope_for(iid), VAULT_TYPE["name"], typed_first)
    mid = _found(db, iid, uid, "Asha")
    words = _beside(chosen_as)
    assert chosen_as not in _typed_again(
        db, iid, uid, mid, words
    )  # a detail of this text matches in any case
    hid = str(_detail(db, iid, mid)["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    hide_again(db, iid, hid, by=uid)
    out = message(db, iid, uid, "mujhe asha hai ki refund aayega", seq=2)[1]
    assert (out.hidden_count == 1) is hindi_hidden
    assert message(db, iid, uid, "Asha called again.", seq=3)[1].hidden_count == 1


# ---- what only the rules found -------------------------------------------------------------------------------------


@pytest.mark.parametrize("assistant", [True, False], ids=["assistant-on", "assistant-off"])
@pytest.mark.parametrize("typed", [NAME, NAME.lower(), NAME.upper()])
def test_bld_c265_a_found_name_in_our_tables_is_hidden_in_the_persons_next_message(
    hdb: Any, typed: str, assistant: bool
) -> None:
    db = hdb
    if not assistant:
        _assistant_off(db)
    uid, code = person(db)
    iid = idea(db, code)
    _found(db, iid, uid, NAME)
    mid, out = message(db, iid, uid, _alone(typed), seq=2, gatekeeper=assistant)
    assert out.masked == _alone(mask("name", typed))
    row = _detail(db, iid, mid)  # its own row: in the person's list, with "Show it"
    assert (row["state"], row["found_by"]) == ("hidden", "patterns")
    show(db, iid, str(row["id"]), reason=REASON, by=uid)
    assert masked_message(db, mid) == _alone(typed)


def test_bld_c265_a_found_name_in_devanagari_is_hidden_in_the_next_message(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    mid, _ = message(db, iid, uid, f"Folio {made_up()[0]} रवि शर्मा का है")
    assert "रवि" not in masked_message(db, mid)
    _, out = message(db, iid, uid, "रवि शर्मा को हमने एक हफ्ता रुकने को कहा।", seq=2)
    assert "रवि" not in out.masked and "शर्मा" not in out.masked


@pytest.mark.parametrize("word", ["R07", "Groww", "Bajaj Finserv", "Aditya Birla", "Kiran Raxqzv"])
def test_bld_c265_anything_else_the_rules_took_for_a_name_stays_as_typed_in_the_next_message(
    hdb: Any, word: str
) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _found(db, iid, uid, word)
    text = f"Nobody knows what {word} said about it."
    assert message(db, iid, uid, text, seq=2)[1].masked == text


def _english(db: Any, mid: str) -> str | None:
    row = db.execute("SELECT text_en_encrypted FROM idea_messages WHERE id = %s", (mid,)).fetchone()
    return open_text("idea_messages", "text_en_encrypted", mid, row["text_en_encrypted"])


def test_bld_c265_the_english_copy_of_a_message_hides_it_too(hdb: Any) -> None:
    db = hdb
    _assistant_off(db)
    uid, code = person(db)
    owner = Owner(uid, code)
    iid, _ = store.create(db, owner, LAPTOP, text=_beside(NAME))
    mid, _ = store.add_message(
        db, owner, iid, LAPTOP, text="Humne ek hafta rukne ko kaha.", text_en=_alone(NAME)
    )
    assert _english(db, mid) == _alone(MASKED)
    later = f"The branch told {NAME} again."
    store.edit_message(db, owner, iid, mid, LAPTOP, text="Branch ne phir bataya.", text_en=later)
    assert _english(db, mid) == later.replace(NAME, MASKED)


def test_bld_c265_the_english_copy_hides_what_its_own_message_hides(hdb: Any) -> None:
    """Also a name that is not in our tables, and with nothing else to hide in its sentence of the copy."""
    db = hdb
    _assistant_off(db)
    name = made_up_name()
    uid, code = person(db)
    owner = Owner(uid, code)
    iid, _ = store.create(db, owner, LAPTOP, text="The form is late.")
    mid, _ = store.add_message(
        db,
        owner,
        iid,
        LAPTOP,
        text=f"Folio {made_up()[0]} {name} ka hai.",
        text_en=f"The form is for {name}.",
    )
    assert name not in masked_message(db, mid)
    assert _english(db, mid) == f"The form is for {mask('name', name)}."


def test_bld_c265_the_english_copy_follows_the_choice_on_its_own_message(hdb: Any) -> None:
    """The copy has no rows of its own, so no "Show it". What the person shows on another message does not open it: one
    message must not hide a name in one copy and show it in the other. Numbers are hidden in it whatever they show, as
    before."""
    db = hdb
    _assistant_off(db)
    uid, code = person(db)
    owner = Owner(uid, code)
    iid, _ = store.create(db, owner, LAPTOP, text=_beside(NAME))
    first = str(db.execute("SELECT id FROM idea_messages WHERE idea_uuid = %s", (iid,)).fetchone()["id"])
    show(db, iid, str(_detail(db, iid, first)["id"]), reason=REASON, by=uid)

    folio = made_up()[0]
    words, english = f"Folio {folio} {NAME} ka hai.", f"Folio {folio} belongs to {NAME}."
    mid, _ = store.add_message(db, owner, iid, LAPTOP, text=words, text_en=english)
    hidden = english.replace(folio, mask("folio", folio)).replace(NAME, MASKED)
    assert (NAME in masked_message(db, mid), _english(db, mid)) == (False, hidden)

    hid = str(_detail(db, iid, mid)["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    store.edit_message(db, owner, iid, mid, LAPTOP, text=words, text_en=english)
    assert NAME in masked_message(db, mid)
    assert _english(db, mid) == english.replace(folio, mask("folio", folio))

    hide_again(db, iid, hid, by=uid)
    assert (NAME in masked_message(db, mid), _english(db, mid)) == (False, hidden)


def test_bld_c265_a_show_it_kept_against_carrying_does_not_open_the_english_copy_beside_a_folio(
    hdb: Any,
) -> None:
    db = hdb
    _assistant_off(db)
    uid, code = person(db)
    owner = Owner(uid, code)
    iid, _ = store.create(db, owner, LAPTOP, text=_beside(NAME))
    mid = str(db.execute("SELECT id FROM idea_messages WHERE idea_uuid = %s", (iid,)).fetchone()["id"])
    show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
    folio, words = made_up()[0], f"Yeh {NAME} ka hai."
    for english, expected in (
        (f"It is for {NAME}.", f"It is for {NAME}."),
        (f"Folio {folio} is for {NAME}.", f"Folio {folio} is for {NAME}.".replace(folio, mask("folio", folio)).replace(NAME, MASKED)),
    ):  # fmt: skip
        store.edit_message(db, owner, iid, mid, LAPTOP, text=words, text_en=english)
        assert (masked_message(db, mid), _english(db, mid)) == (words, expected)


@pytest.mark.parametrize("again", ["names pass", "re-check"])
@pytest.mark.parametrize("typed", [NAME, "सुनीता जोशी"], ids=["same spelling", "the other script"])
def test_bld_c265_an_english_copy_stored_before_is_read_again(hdb: Any, typed: str, again: str) -> None:
    """Before, only numbers were hidden in it, and the person's own words for it are not kept: it is read as it stands, and
    a mask in it counts as the detail it stands for."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    folio = made_up()[0]
    mid, _ = message(db, iid, uid, f"Folio {folio} {typed} ka hai.")
    assert typed not in masked_message(db, mid)
    copy = "Folio {folio} belongs to {name}. Groww replied. The branch called."
    _store_english(db, mid, copy.format(folio=mask("folio", folio), name=NAME))

    def read_again() -> None:
        if again == "names pass":
            backfill.run(db, {"ideas": [iid]})
        else:
            recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": uid})

    read_again()
    hidden = copy.format(folio=mask("folio", folio), name=MASKED)
    assert _english(db, mid) == hidden
    read_again()
    assert _english(db, mid) == hidden


def test_bld_c265_an_english_copy_stored_before_keeps_what_its_message_shows(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    folio = made_up()[0]
    mid, _ = message(db, iid, uid, f"Folio {folio} {NAME} ka hai.")
    show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
    stored = f"Folio {mask('folio', folio)} belongs to {NAME}."
    _store_english(db, mid, stored)
    assert backfill.run(db, {"ideas": [iid]})["other_copies"] == 0
    assert _english(db, mid) == stored


def _store_english(db: Any, mid: str, text: str) -> None:
    """The English copy as the code before BLD-C265 left it."""
    db.execute(
        "UPDATE idea_messages SET text_en_encrypted = %s WHERE id = %s",
        (seal_text("idea_messages", "text_en_encrypted", mid, text), mid),
    )


# ---- whose texts ---------------------------------------------------------------------------------------------------


def test_bld_c265_another_persons_text_and_another_idea_stay_as_typed(hdb: Any) -> None:
    db = hdb
    chosen = made_up_name()
    uid, code = person(db)
    other, _ = person(db)
    iid, second = idea(db, code, shared=True), idea(db, code)
    _found(db, iid, uid, NAME)
    _chosen(db, iid, uid, chosen, seq=2)
    for name in (NAME, chosen):
        assert conversation(db, iid, other, _alone(name))[1].masked == _alone(name)
        assert message(db, second, uid, _alone(name), seq=1 if name == NAME else 2)[1].masked == _alone(name)


def test_bld_c265_what_a_colleague_hid_carries_into_their_own_next_text_only(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    assert NAME not in conversation(db, iid, other, _beside(NAME))[1].masked
    assert conversation(db, iid, other, _alone(NAME))[1].masked == _alone(MASKED)
    assert message(db, iid, uid, _alone(NAME))[1].masked == _alone(NAME)


def test_bld_c265_a_name_in_the_persons_own_ask_or_file_carries_into_their_next_message(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    asked, filed = idea(db, code), idea(db, code)
    with db.transaction():
        hide_text(db, asked, _beside(NAME), by=uid, source="teamup", source_id=f"{uuid.uuid4()}:ask")
    assert message(db, asked, uid, _alone(NAME))[1].masked == _alone(MASKED)
    _file(db, filed, uid, code)
    assert message(db, filed, uid, _alone(NAME))[1].masked == _alone(MASKED)


def _file(db: Any, iid: str, by: str, code: str, text: str | None = None) -> str:
    """A checked file this person added, its text read by hide as the file check does. Returns its id."""
    att = _next_id(db)
    db.execute(
        "INSERT INTO attachments (id, idea_uuid, uploaded_by_code, uploaded_by_user, name, mime, bytes, store_key, "
        "state, kind, file_state) VALUES (%s, %s, %s, %s, 'notes.pdf', 'application/pdf', 1200, %s, 'clean', 'file', "
        "'checked')",
        (att, iid, code, by, f"files/{att}"),
    )
    with db.transaction():
        finds = hide_files.hide_file(
            db, iid, [("page 1", text or _beside(NAME))], by=by, att_id=att, gate=detect.Gate([], checked=True)
        )  # fmt: skip
    assert [kind for kind, _ in finds.found].count("name") == 1
    return att


@pytest.mark.parametrize("where", ["desk", "decline", "file"])
def test_bld_c265_a_name_in_someone_elses_text_does_not_carry_into_the_sharers(hdb: Any, where: str) -> None:
    """A desk question, a lead's decline reason and a reviewer's file are not the sharer's words, though some are kept on
    the sharer's idea."""
    db = hdb
    uid, code = person(db)
    other, other_code = person(db)
    iid = idea(db, code, shared=True)
    if where == "file":
        _file(db, iid, other, other_code)
    else:
        source, source_id = ("desk", None) if where == "desk" else ("teamup", f"{uuid.uuid4()}:decline")
        with db.transaction():
            masked, _ = hide_text(db, iid, _beside(NAME), by=other, source=source, source_id=source_id)
        assert NAME not in masked
    assert message(db, iid, uid, _alone(NAME))[1].masked == _alone(NAME)


def test_bld_c265_a_carried_name_is_hidden_in_the_persons_next_file_and_its_name(hdb: Any) -> None:
    """The file check marks a file with a detail found (DEC-107); a file's name shows on every row that lists it."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    _found(db, iid, uid, NAME)
    att = _file(db, iid, uid, code, _alone(NAME))
    called = f"{NAME} statement.pdf"
    with db.transaction():
        assert hide_files.hide_name(db, iid, called, by=uid, att_id=att) == f"{MASKED} statement.pdf"
        assert hide_files.hide_name(db, iid, called, by=other, att_id=_next_id(db)) == called


def test_bld_c265_hide_it_on_the_titles_own_row_is_the_persons_choice(hdb: Any) -> None:
    """Lane B's case: the names pass found the name in a message and masked the title, which has a row of its own and no
    words behind it. The sharer shows and hides the title's row; the message's was never chosen."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code, title=f"Refunds for {name} are late")
    _found(db, iid, uid, name)
    with db.transaction():
        hide_core.lock(db, iid)
        desk._sweep(db, iid, name, "name", found_by="patterns")
    row = db.execute(
        "SELECT id, span_start FROM hidden_details WHERE idea_uuid = %s AND source = 'title'", (iid,)
    ).fetchone()
    assert row["span_start"] is None
    assert message(db, iid, uid, _alone(name), seq=2)[1].masked == _alone(
        name
    )  # found, and not in our tables
    show(db, iid, str(row["id"]), reason=REASON, by=uid)
    hide_again(db, iid, str(row["id"]), by=uid)
    assert (
        message(db, iid, uid, f"{name} rang twice.", seq=3)[1].masked == f"{mask('name', name)} rang twice."
    )


def test_bld_c265_the_pass_after_send_masks_a_found_name_in_the_title(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, shared=True, title=f"Refunds for {NAME} are late")
    _found(db, iid, uid, NAME)
    with db.transaction():
        hide_core.lock(db, iid)
        row = dict(db.execute("SELECT * FROM ideas WHERE id = %s FOR UPDATE", (iid,)).fetchone())
        assert check._final_pass(db, row, uid) == 1
    title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
    assert title == f"Refunds for {MASKED} are late"


def test_bld_c265_the_pass_after_send_leaves_a_name_the_person_shows(hdb: Any) -> None:
    """Lane E's limit on the case above: the person's "Show it" holds in the title too."""
    db = hdb
    uid, code = person(db)
    title = f"Refunds for {NAME} are late"
    iid = idea(db, code, shared=True, title=title)
    mid = _found(db, iid, uid, NAME)
    show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
    with db.transaction():
        hide_core.lock(db, iid)
        row = dict(db.execute("SELECT * FROM ideas WHERE id = %s FOR UPDATE", (iid,)).fetchone())
        assert check._final_pass(db, row, uid) == 0
    assert db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"] == title


# ---- the latest choice holds ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", [NAME, "not in our tables"])
def test_bld_c265_show_it_stops_it_and_hide_it_starts_it_again(hdb: Any, name: str) -> None:
    db = hdb
    name = NAME if name == NAME else made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    mid, hid = _chosen(db, iid, uid, name)
    show(db, iid, hid, reason=REASON, by=uid)
    assert message(db, iid, uid, _alone(name), seq=2)[1].masked == _alone(name)
    hide_again(db, iid, hid, by=uid)
    assert message(db, iid, uid, _alone(name), seq=3)[1].masked == _alone(mask("name", name))
    assert name not in masked_message(db, mid)


def test_bld_c265_show_it_on_a_carried_place_stops_it_and_leaves_the_first_hidden(hdb: Any) -> None:
    """Lane E's case, across BLD-C264 and this: "Hide it" in A, carried into B, "Show it" on B only, then C typed."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    a, _ = _chosen(db, iid, uid, name)
    b, out = message(db, iid, uid, _alone(name), seq=2)
    assert out.masked == _alone(mask("name", name))
    show(db, iid, str(_detail(db, iid, b)["id"]), reason=REASON, by=uid)
    assert message(db, iid, uid, f"{name} rang twice.", seq=3)[1].masked == f"{name} rang twice."
    assert masked_message(db, b) == _alone(name)
    assert name not in masked_message(db, a)


def test_bld_c265_hide_it_counts_again_when_the_shown_place_is_edited_away(hdb: Any) -> None:
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    _chosen(db, iid, uid, name)
    b, _ = message(db, iid, uid, _alone(name), seq=2)
    show(db, iid, str(_detail(db, iid, b)["id"]), reason=REASON, by=uid)
    assert message(db, iid, uid, f"{name} rang.", seq=3)[1].masked == f"{name} rang."
    _typed_again(db, iid, uid, b, "The form came back twice.")
    assert message(db, iid, uid, f"{name} rang.", seq=4)[1].masked == f"{mask('name', name)} rang."


@pytest.mark.parametrize("first", ["carried", "found here"])
def test_bld_c265_show_it_stops_the_carrying_and_nothing_else(hdb: Any, first: str) -> None:
    """The name is hidden in another of their texts, so each autosave here would carry it back in. What the rules find in
    this text by themselves is hidden as before: the folio typed again hides the name again, and "Show it" shows it again
    (lane E, 4 Dec)."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    if first == "carried":
        _found(db, iid, uid, NAME)
        mid, _ = message(db, iid, uid, _alone(NAME), seq=2)
    else:
        mid = _found(db, iid, uid, NAME, seq=2)
    show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
    assert _typed_again(db, iid, uid, mid, f"{NAME} called.") == f"{NAME} called."
    if first == "found here":
        _found(db, iid, uid, NAME)
    for words in (f"{NAME} called again.", f"{NAME} rang again.", f"Last week {NAME} called again."):
        assert _typed_again(db, iid, uid, mid, words) == words
    row = _detail(db, iid, mid)
    assert (row["state"], row["reason"]) == ("shown", REASON)
    assert words[row["span_start"] : row["span_end"]] == NAME

    folio = _beside(NAME)
    for _ in range(2):
        assert NAME not in _typed_again(db, iid, uid, mid, folio)
    row = _detail(db, iid, mid)
    assert (row["state"], row["reason"]) == ("hidden", None)
    show(db, iid, str(row["id"]), reason=REASON, by=uid)
    for words in (folio, f"{folio} Please help."):
        assert NAME in _typed_again(db, iid, uid, mid, words)


def test_bld_c265_a_carried_place_elsewhere_does_not_keep_the_name_shown_beside_a_folio(hdb: Any) -> None:
    """A value hidden in another text, by that text itself, keeps a shown place going while the folio is out. That is as
    before. A place that was only carried there did not exist before, so it must not."""
    db = hdb
    uid, code = person(db)
    for itself in (True, False):
        iid = idea(db, code)
        a = _found(db, iid, uid, NAME)
        message(db, iid, uid, _beside(NAME) if itself else _alone(NAME), seq=2)
        show(db, iid, str(_detail(db, iid, a)["id"]), reason=REASON, by=uid)
        assert _typed_again(db, iid, uid, a, _alone(NAME)) == _alone(NAME)
        assert (NAME in _typed_again(db, iid, uid, a, _beside(NAME))) is itself


@pytest.mark.parametrize("kept", ["on a carried place", "after the folio went"])
def test_bld_c265_a_show_it_kept_against_carrying_opens_nothing_else(hdb: Any, kept: str) -> None:
    """A value someone chose to hide stays out of the title and the previews, as before. Before, this place had no row."""
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    if kept == "on a carried place":
        _chosen(db, iid, uid, name)
        mid, _ = message(db, iid, uid, _alone(name), seq=2)
        show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
        assert masked_message(db, mid) == _alone(name)
    else:
        mid = _found(db, iid, uid, name, seq=2)
        show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
        assert _typed_again(db, iid, uid, mid, _alone(name)) == _alone(name)
        first = _found(db, iid, uid, name)
        db.execute(
            "INSERT INTO audit_log (actor, action, entity, after) VALUES (%s, 'hide.rehidden', %s, %s)",
            (f"user:{uid}", f"idea:{iid}", Jsonb({"hidden_id": str(_detail(db, iid, first)["id"])})),
        )
    assert _chosen_values(db, iid)[name] is True


def test_bld_c265_a_find_in_another_text_still_reaches_a_name_shown_on_a_carried_place(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gatekeeper names it in a colleague's message: it is then masked in every text of the idea, as before."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    _found(db, iid, uid, NAME)
    mid, _ = message(db, iid, uid, _alone(NAME), seq=2)
    show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
    theirs, _ = conversation(db, iid, other, _alone(NAME))

    def names_it(conn: Any, text: str, scope: str) -> detect.Gate:
        return detect.Gate(
            [detect.Found(s, e, "name", NAME, "gatekeeper") for s, e in detect.occurrences(text, NAME)], checked=True
        )  # fmt: skip

    monkeypatch.setattr(detect, "gatekeeper_finds", names_it)
    recheck.run(db, {"idea_uuid": iid, "source": "conversation", "source_id": theirs, "by": other})

    assert masked_message(db, mid) == _alone(MASKED)
    assert _detail(db, iid, mid)["state"] == "hidden"


@pytest.mark.parametrize("again", ["names pass", "re-check"])
def test_bld_c265_reading_a_text_again_keeps_a_show_it_on_a_carried_place(hdb: Any, again: str) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _found(db, iid, uid, NAME)
    mid, _ = message(db, iid, uid, _alone(NAME), seq=2)
    show(db, iid, str(_detail(db, iid, mid)["id"]), reason=REASON, by=uid)
    for _ in range(2):
        if again == "names pass":
            backfill.run(db, {"ideas": [iid]})
        else:
            recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": uid})
        assert masked_message(db, mid) == _alone(NAME)
        assert _detail(db, iid, mid)["state"] == "shown"


def test_bld_c265_a_name_the_person_shows_stays_readable_beside_a_carried_one(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _found(db, iid, uid, NAME)
    second = _found(db, iid, uid, "Farhan Qureshi", seq=2)
    show(db, iid, str(_detail(db, iid, second)["id"]), reason=REASON, by=uid)
    _, out = message(db, iid, uid, f"{NAME} called with Farhan Qureshi.", seq=3)
    assert out.masked == f"{MASKED} called with Farhan Qureshi."


def test_bld_c265_the_desks_hide_still_reaches_everyone_on_its_own_idea(hdb: Any) -> None:
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    reviewer, _ = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    mid, _ = message(db, iid, uid, _alone(name))
    at = _alone(name).index(name)
    desk_hide(
        db,
        iid,
        source_kind="message",
        source_id=mid,
        start=at,
        end=at + len(name),
        by=reviewer,
        selected=name,
    )
    for who in (uid, other):
        assert conversation(db, iid, who, _alone(name.lower()))[1].masked == _alone(
            mask("name", name.lower())
        )


# ---- a choice outlives the text it was made in ---------------------------------------------------------------------


def test_bld_c265_a_choice_carried_on_holds_after_its_first_text_loses_the_name(hdb: Any) -> None:
    db = hdb
    name = made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    a, _ = _chosen(db, iid, uid, name)
    b, _ = message(db, iid, uid, _alone(name), seq=2)
    assert name not in masked_message(db, b)
    _typed_again(db, iid, uid, a, "The form came back twice.")
    assert [d for d in details_for(db, iid, "message", a) if d["kind"] == "name"] == []
    assert (
        message(db, iid, uid, f"{name} rang twice.", seq=3)[1].masked == f"{mask('name', name)} rang twice."
    )
    assert _chosen_values(db, iid)[name] is True


def test_bld_c265_a_found_name_carried_twice_is_still_not_chosen(hdb: Any) -> None:
    """Chosen values are masked in a title or a reason even where their own source shows them (BLD-C264). Nobody chose
    this one, so carrying it must not make it look chosen, in `hidden_now` or in the one-time job."""
    db = hdb
    uid, code = person(db)
    title = f"Refunds for {NAME} are late"
    iid = idea(db, code, title=title)
    _found(db, iid, uid, NAME)
    for seq in (2, 3):
        assert message(db, iid, uid, _alone(NAME), seq=seq)[1].masked == _alone(MASKED)
    assert _chosen_values(db, iid)[NAME] is False
    assert rehidden.run(db, {"ideas": [iid]})["copies"] == 0
    assert db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"] == title


def test_bld_c265_a_place_carried_before_the_choice_keeps_it_from_its_next_save(hdb: Any) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    a = _found(db, iid, uid, NAME)
    b, _ = message(db, iid, uid, _alone(NAME), seq=2)
    hid = str(_detail(db, iid, a)["id"])
    show(db, iid, hid, reason=REASON, by=uid)
    hide_again(db, iid, hid, by=uid)
    for _ in range(2):
        _typed_again(db, iid, uid, b, _alone(NAME))
    _typed_again(db, iid, uid, a, "The form came back twice.")
    assert _chosen_values(db, iid)[NAME] is True
    rows = db.execute(
        "SELECT after FROM audit_log WHERE action = 'hide.carried' AND entity = %s ORDER BY id",
        (f"idea:{iid}",),
    ).fetchall()
    assert [(r["after"]["hidden_id"], r["after"]["chosen"]) for r in rows] == [
        (str(_detail(db, iid, b)["id"]), False), (str(_detail(db, iid, b)["id"]), True),
    ]  # fmt: skip


def test_bld_c265_what_everyones_texts_hide_is_as_before(hdb: Any) -> None:
    db = hdb
    chosen, desks = made_up_name(), made_up_name()
    uid, code = person(db)
    reviewer, _ = person(db)
    iid = idea(db, code, shared=True)
    _found(db, iid, uid, NAME)
    _chosen(db, iid, uid, chosen, seq=2)
    assert hide_core.known_values(db, iid) == {}
    mid, _ = message(db, iid, uid, _alone(desks), seq=3)
    at = _alone(desks).index(desks)
    desk_hide(
        db, iid, source_kind="message", source_id=mid, start=at, end=at + len(desks), by=reviewer, selected=desks
    )  # fmt: skip
    assert hide_core.known_values(db, iid) == {desks: ("name", "reviewer")}


# ---- the same words, the same copy ---------------------------------------------------------------------------------


@pytest.mark.parametrize("word", ["Groww", "Vizag branch", "R07"])
def test_bld_c265_the_second_save_and_the_re_check_give_the_same_copy(hdb: Any, word: str) -> None:
    """After the first save the carried name has a row on this text. It must not then count as a detail of its own and
    take the ordinary word beside it."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _found(db, iid, uid, NAME)
    words = f"{NAME} called about {word} again."
    expected = words.replace(NAME, MASKED)
    mid, out = message(db, iid, uid, words, seq=2)
    assert out.masked == expected
    for _ in range(2):
        assert _typed_again(db, iid, uid, mid, words) == expected
    recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": uid})
    assert masked_message(db, mid) == expected


def test_bld_c265_a_name_found_in_the_text_itself_counts_as_before_when_the_text_changes(hdb: Any) -> None:
    """Never less than before: a name the rules found here, beside a folio that is then taken out, still hides a customer's
    name typed beside it, in our tables or not."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    mid = _found(db, iid, uid, NAME)
    out = _typed_again(db, iid, uid, mid, f"{NAME} asked Thangaraj Muthusamy about the refund.")
    assert out == f"{MASKED} asked {mask('name', 'Thangaraj Muthusamy')} about the refund."


def test_bld_c265_a_place_carried_first_and_found_here_later_counts_as_found_here(hdb: Any) -> None:
    """Lane A's case: the mark that says "this came from another text" ends once a save finds the name in this text. One
    audit row each, not one for every autosave."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    _found(db, iid, uid, NAME)
    mid, _ = message(db, iid, uid, f"{NAME} called.", seq=2)
    for _ in range(2):
        _typed_again(db, iid, uid, mid, f"{NAME} called again.")
    for _ in range(2):
        _typed_again(db, iid, uid, mid, _beside(NAME))
    out = _typed_again(db, iid, uid, mid, f"{NAME} asked Thangaraj Muthusamy about the refund.")
    assert out == f"{MASKED} asked {mask('name', 'Thangaraj Muthusamy')} about the refund."
    (hid,) = [str(d["id"]) for d in details_for(db, iid, "message", mid) if d["masked"] == MASKED]
    for action in ("hide.carried", "hide.found_here"):
        rows = db.execute(
            "SELECT actor, after FROM audit_log WHERE action = %s AND entity = %s", (action, f"idea:{iid}")
        ).fetchall()
        assert [(r["actor"], r["after"]["hidden_id"]) for r in rows] == [(f"user:{uid}", hid)]


def test_bld_c265_the_re_check_does_not_spread_a_carried_name_to_a_colleagues_text(hdb: Any) -> None:
    """Lane B's case: a re-check masks what is new on its text in the whole idea. Every text typed with the assistant off
    is re-checked when it is switched on, so a carried name would have reached every colleague's text."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    old, _ = message(db, iid, uid, _alone(NAME))
    _found(db, iid, uid, NAME, seq=2)
    theirs, out = conversation(db, iid, other, _alone(NAME))
    assert out.masked == _alone(NAME)

    recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": old, "by": uid})

    assert masked_message(db, old) == _alone(MASKED)
    assert masked_in(db, "conversation_entries", theirs) == _alone(NAME)


def test_bld_c265_the_gatekeeper_finding_a_carried_name_hides_it_for_everyone_as_before(
    hdb: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Typed with the assistant off, the name was carried here. Once the gatekeeper reads the text and names it, it is a
    find of its own: in every copy of the idea and in everyone's next text."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True, title=f"Refunds for {NAME} are late")
    theirs, _ = conversation(db, iid, other, _alone(NAME))
    _found(db, iid, uid, NAME)
    mid, _ = message(db, iid, uid, _alone(NAME), seq=2, gatekeeper=False)
    assert _detail(db, iid, mid)["found_by"] == "patterns"

    def names_it(conn: Any, text: str, scope: str) -> detect.Gate:
        return detect.Gate(
            [detect.Found(s, e, "name", NAME, "gatekeeper") for s, e in detect.occurrences(text, NAME)], checked=True
        )  # fmt: skip

    monkeypatch.setattr(detect, "gatekeeper_finds", names_it)
    recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": mid, "by": uid})

    assert _detail(db, iid, mid)["found_by"] == "gatekeeper"
    assert masked_in(db, "conversation_entries", theirs) == _alone(MASKED)
    title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
    assert title == f"Refunds for {MASKED} are late"
    monkeypatch.setattr(detect, "gatekeeper_finds", lambda conn, text, scope: detect.Gate([], checked=True))
    assert conversation(db, iid, other, f"{NAME} rang.")[1].masked == f"{MASKED} rang."


def test_bld_c265_the_names_pass_carries_into_the_persons_older_texts_and_no_one_elses(hdb: Any) -> None:
    """The pass reads every stored text once more, each as its own typer's."""
    db = hdb
    uid, code = person(db)
    other, _ = person(db)
    iid = idea(db, code, shared=True)
    old, _ = message(db, iid, uid, _alone(NAME))
    theirs, _ = conversation(db, iid, other, _alone(NAME))
    _found(db, iid, uid, NAME, seq=2)
    assert masked_message(db, old) == _alone(NAME)

    backfill.run(db, {"ideas": [iid]})

    assert masked_message(db, old) == _alone(MASKED)
    assert masked_in(db, "conversation_entries", theirs) == _alone(NAME)


def test_bld_c265_the_re_check_of_an_older_message_hides_it_there_and_keeps_what_is_shown(hdb: Any) -> None:
    db = hdb
    hidden, shown = made_up_name(), made_up_name()
    uid, code = person(db)
    iid = idea(db, code)
    # In two sentences: "Hide it" below masks the first name here too, and a detail hides a name beside it, as before.
    old, _ = message(db, iid, uid, f"{hidden} came to the branch. We told {shown} to wait.")
    assert hidden in masked_message(db, old)  # nobody has hidden anything yet
    _chosen(db, iid, uid, hidden, seq=2)
    other = _found(db, iid, uid, shown, seq=3)
    show(db, iid, str(_detail(db, iid, other)["id"]), reason=REASON, by=uid)

    recheck.run(db, {"idea_uuid": iid, "source": "message", "source_id": old, "by": uid})

    assert masked_message(db, old) == f"{mask('name', hidden)} came to the branch. We told {shown} to wait."
    assert _detail(db, iid, old)["state"] == "hidden"
    assert shown in masked_message(db, other)
