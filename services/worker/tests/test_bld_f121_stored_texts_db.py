"""BLD-F121 against a migrated test database: the stored-words pass reads the addresses of stored links (L-HIDE.files,
non-negotiable 4); a text that will not open is counted and left as it is; one that fails does not hold up the others and the
pass is not finished; and neither of the two one-time jobs changes anything on a server with another key. Numbers are made up
for each test."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote

import pytest

from attachments import files as F
from core import crypto
from hide import backfill, desk, keys, links, recheck, rehidden, show
from hide import detect as hide_detect
from hide.core import details_for, own_words, scope_for
from hide.detect import mask
from onepc.context import seal_text
from pii import vault
from pii.vectors import in_script
from tests import helpers
from tests.test_bld_f119_hindi_numbers import digits
from tests.test_bld_f119_hindi_numbers_db import phone_in_hindi_digits, r8
from tests.test_hide_store import (
    count,
    hdb,
    idea,
    masked_message,
    message,
    pass_counts,
    person,
)

pytestmark = pytest.mark.stack

__all__ = ["hdb", "r8"]  # the fixtures, used by name

SITE = "https://intranet.kfintech.example"
ONE_BYTE = b"\x00"  # a sealed text that will not open
SPOILED = {
    "words": "UPDATE idea_words_sealed SET text_encrypted = %s WHERE source_id = %s",
    "address": "UPDATE attachments SET url_encrypted = %s WHERE id = %s",
    "values": "UPDATE pseudonym_vault SET value_encrypted = %s WHERE scope_id = %s",
}


def a_phone() -> tuple[str, str]:
    """(as it reads, with its space; its mask)."""
    phone = digits(8, "6789") + "10"
    return f"{phone[:5]} {phone[5:]}", mask("phone", phone)


def add_link(db: Any, uid: str, iid: str, address: str) -> str:
    return str(F.accept_link(db, user_id=uid, url=address, draft_id=iid)["id"])


def seen(db: Any, att: str, *, uploader: bool = False) -> tuple[str, str]:
    """(the address, the row's name) as the person who added the link gets them, or everyone else."""
    item = F.item_json(db, F._load(db, att), uploader=uploader, opens=False)
    return item["url"], item["name"]


# ---- links ---------------------------------------------------------------------------------------------------------


@pytest.fixture
def as_typed(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """Links read as r8 read them, until `undo`: as they are typed only."""
    monkeypatch.setattr(links, "find", hide_detect.find)
    return monkeypatch


@pytest.mark.parametrize(
    ("address", "name"),
    [
        ("{site}/list?p={phone}&x=1", "{host}/list"),
        ("{site}/calls/{phone}/list?x=1", "{host}/calls/{phone}/list"),
    ],
)
@pytest.mark.parametrize("space", ["%20", "+"])
def test_bld_f121_the_pass_hides_a_number_in_a_stored_links_address_in_every_copy_once(
    hdb: Any, as_typed: pytest.MonkeyPatch, address: str, name: str, space: str
) -> None:
    db = hdb
    phone, masked = a_phone()
    uid, code = person(db)
    iid = idea(db, code, title=f"Calls to {phone} ring out")
    host = SITE.removeprefix("https://")
    typed = address.format(site=SITE, phone=phone.replace(" ", space))
    att = add_link(db, uid, iid, typed)
    assert seen(db, att)[0] == typed  # r8 left it
    as_typed.undo()

    out = backfill.run(db, {"ideas": [iid]})

    assert out == pass_counts(links=1, details=1, other_copies=1)
    assert seen(db, att) == (address.format(site=SITE, phone=masked), name.format(host=host, phone=masked))
    assert seen(db, att, uploader=True)[0] == typed
    title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
    assert title == f"Calls to {masked} ring out"
    assert [v for _, v in vault.mapping(db, scope_for(iid)).values()] == [phone]
    for written in (phone, phone.replace(" ", space)):
        assert helpers.tables_containing(db, written) == []

    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(links=1)
    assert seen(db, att)[0] == address.format(site=SITE, phone=masked)


def test_bld_f121_a_number_in_hindi_digits_in_a_stored_links_path_hides_in_its_rows_name_too(
    hdb: Any, as_typed: pytest.MonkeyPatch
) -> None:
    db = hdb
    phone = in_script(digits(8, "6789") + "10")
    uid, code = person(db)
    iid = idea(db, code)
    att = add_link(db, uid, iid, f"{SITE}/calls/{quote('फोन ' + phone)}/list")
    before = seen(db, att)
    as_typed.undo()

    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(links=1, details=1)

    address, name = seen(db, att)
    assert quote(phone) in before[0] and quote(phone) in before[1]
    assert quote(phone) not in address and "Phone ••••१०/list" in address
    assert quote(phone) not in name and name.endswith("Phone ••••१०/list")


def test_bld_f121_the_pass_leaves_a_number_in_a_link_the_person_chose_to_show(hdb: Any) -> None:
    db = hdb
    phone, _ = a_phone()
    uid, code = person(db)
    iid = idea(db, code)
    typed = f"{SITE}/list?p={phone.replace(' ', '%20')}"
    att = add_link(db, uid, iid, typed)
    row = db.execute("SELECT id FROM hidden_details WHERE source_id = %s", (f"{att}:name",)).fetchone()
    show(db, iid, str(row["id"]), reason="made_up_example", by=uid)

    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(links=1)

    kept = db.execute("SELECT state, reason FROM hidden_details WHERE idea_uuid = %s", (iid,)).fetchall()
    assert [(r["state"], r["reason"]) for r in kept] == [("shown", "made_up_example")]
    assert seen(db, att)[0] == typed


def test_bld_f121_a_link_added_now_hides_it_at_once(hdb: Any) -> None:
    db = hdb
    phone, masked = a_phone()
    uid, code = person(db)
    iid = idea(db, code)
    typed = f"{SITE}/calls/{phone.replace(' ', '%20')}/list"
    att = add_link(db, uid, iid, typed)
    assert seen(db, att)[0] == f"{SITE}/calls/{masked}/list" and masked in seen(db, att)[1]
    assert seen(db, att, uploader=True)[0] == typed
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(links=1)


def test_bld_f121_a_link_with_nothing_to_hide_keeps_its_name(hdb: Any) -> None:
    """Its name is made again only when the address has a detail: an older row may be named another way."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    att = add_link(db, uid, iid, f"{SITE}/ops/R07?web=1")
    db.execute("UPDATE attachments SET name = 'The R07 list' WHERE id = %s", (att,))
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(links=1)
    assert seen(db, att)[1] == "The R07 list"


def test_bld_f121_a_name_the_person_shows_in_a_link_is_not_hidden_there_because_of_another_text(
    hdb: Any,
) -> None:
    """The address writes its space as "%20". What they show in it is looked for as it reads, so their choice stays."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    beside = f"Folio {digits(7)}/89 belongs to Sunita Joshi."
    message(db, iid, uid, beside)
    typed = f"{SITE}/list?n=Sunita%20Joshi"
    att = add_link(db, uid, iid, typed)
    (row,) = db.execute("SELECT id FROM hidden_details WHERE source_id = %s", (f"{att}:name",)).fetchall()
    show(db, iid, str(row["id"]), reason="made_up_example", by=uid)
    assert seen(db, att)[0] == typed

    for _ in range(2):
        assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=1, links=1)
        assert seen(db, att)[0] == typed


# ---- texts that will not open, and texts that fail -----------------------------------------------------------------


def three(db: Any, monkeypatch: pytest.MonkeyPatch) -> tuple[str, list[str], list[str], list[str]]:
    """An idea with three messages r8 left a number in: (its uuid, the messages, the numbers, what they read now). The
    second has the first one's number as well."""
    uid, code = person(db)
    iid = idea(db, code)
    made = [phone_in_hindi_digits() for _ in range(3)]
    texts = [text for text, _, _ in made]
    texts[1] = f"{texts[1]}। {made[0][1]} भी"
    mids = [message(db, iid, uid, text, seq=n)[0] for n, text in enumerate(texts, start=1)]
    assert [masked_message(db, m) for m in mids] == texts
    monkeypatch.undo()
    return iid, mids, [number for _, number, _ in made], texts


@pytest.fixture
def audited(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """An audit name of the test's own: `audit_log` is append-only. Set by hand, so that `monkeypatch.undo` leaves it."""
    was = backfill.SOME
    backfill.SOME = f"job:{backfill.JOB}:test-{uuid.uuid4().hex[:8]}"
    yield backfill.SOME
    backfill.SOME = was


DONE = "SELECT count(*) AS n FROM audit_log WHERE entity = %s"


def test_bld_f121_a_text_that_will_not_open_is_counted_and_left_as_it_is(
    hdb: Any, r8: pytest.MonkeyPatch, audited: str, caplog: pytest.LogCaptureFixture
) -> None:
    db = hdb
    caplog.set_level(logging.DEBUG)
    iid, mids, numbers, _ = three(db, r8)
    db.execute(SPOILED["words"], (ONE_BYTE, mids[1]))

    out = backfill.run(db, {"ideas": [iid]})

    assert (out["texts"], out["details"], out["unreadable"], out["failed"]) == (2, 2, 1, 0)
    assert numbers[0] not in masked_message(db, mids[0]) and numbers[2] not in masked_message(db, mids[2])
    # The copy others read opens, so the first message's number is masked in it. The person's own words stay as they are
    # kept: they were not written over with that copy.
    other = masked_message(db, mids[1])
    assert numbers[0] not in other and numbers[1] in other
    kept = db.execute(
        "SELECT text_encrypted FROM idea_words_sealed WHERE source_id = %s", (mids[1],)
    ).fetchone()
    assert bytes(kept["text_encrypted"]) == ONE_BYTE
    assert count(db, DONE, audited) == 1  # it has finished: nothing can be read in that text
    logged = [r for r in caplog.records if r.getMessage() == "hide.stored_unreadable"]
    assert [r.fields["idea_id"] for r in logged] == [iid]
    assert not any(n in str(r.__dict__) for r in caplog.records for n in numbers)


def test_bld_f121_a_link_that_will_not_open_is_counted(hdb: Any, audited: str) -> None:
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    bad, good = (add_link(db, uid, iid, f"{SITE}/ops/{n}") for n in ("R07", "R08"))
    db.execute(SPOILED["address"], (ONE_BYTE, bad))
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(links=1, unreadable=1)
    assert seen(db, good)[1].endswith("/ops/R08") and count(db, DONE, audited) == 1


def test_bld_f121_a_hidden_value_that_will_not_open_holds_up_its_own_idea_only(
    hdb: Any, r8: pytest.MonkeyPatch, audited: str
) -> None:
    db = hdb
    made = []
    for _ in range(2):
        uid, code = person(db)
        iid = idea(db, code)
        text, number, _ = phone_in_hindi_digits()
        mid, out = message(db, iid, uid, f"Folio {digits(7)}/89 is late. {text}")
        assert len(out.details) == 1 and number in masked_message(db, mid)
        made.append((iid, mid, number))
    r8.undo()
    (bad, bad_mid, bad_number), (good, good_mid, good_number) = made
    db.execute(SPOILED["values"], (ONE_BYTE, scope_for(bad)))

    out = backfill.run(db, {"ideas": [bad, good]})

    # The bad idea's text, and the words about that idea, which are read with what is hidden on it.
    assert (out["texts"], out["details"], out["unreadable"], out["failed"]) == (1, 1, 2, 0)
    assert good_number not in masked_message(db, good_mid)
    assert bad_number in masked_message(db, bad_mid)  # left as it was
    assert count(db, DONE, audited) == 1


def test_bld_f121_a_text_that_fails_does_not_hold_up_the_others_or_count_as_done(
    hdb: Any, r8: pytest.MonkeyPatch, audited: str, caplog: pytest.LogCaptureFixture
) -> None:
    db = hdb
    caplog.set_level(logging.DEBUG)
    iid, mids, numbers, _ = three(db, r8)
    real = recheck.settle
    read: list[str] = []

    def breaks(
        conn: Any, idea_uuid: str, source: str, source_id: str, words: str, *rest: Any, **kw: Any
    ) -> Any:
        read.append(source_id)
        if source_id == mids[1]:
            raise ValueError(words)  # an error that holds the text
        return real(conn, idea_uuid, source, source_id, words, *rest, **kw)

    r8.setattr(recheck, "settle", breaks)
    for _ in range(2):  # at every start, as long as it fails
        read.clear()
        with pytest.raises(LookupError, match=r"^names_backfill_incomplete$"):
            backfill.run(db, {"ideas": [iid]})
        assert read == mids
    assert numbers[0] not in masked_message(db, mids[0]) and numbers[2] not in masked_message(db, mids[2])
    assert numbers[1] in masked_message(db, mids[1])
    assert count(db, DONE, audited) == 0
    row = db.execute("SELECT id FROM idea_words_sealed WHERE source_id = %s", (mids[1],)).fetchone()
    lines = [r for r in caplog.records if r.getMessage() == "hide.stored_failed"]
    assert [r.fields for r in lines] == [
        {"idea_id": iid, "source_code": "message", "stored_id": row["id"], "error_type": "ValueError"}
    ] * 2
    assert not any(n in str(r.__dict__) for r in caplog.records for n in numbers)

    r8.setattr(recheck, "settle", real)  # the next try
    out = backfill.run(db, {"ideas": [iid]})
    assert (out["texts"], out["details"], out["failed"]) == (3, 1, 0)
    assert numbers[1] not in masked_message(db, mids[1]) and count(db, DONE, audited) == 1


# ---- another key ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("wrong", ["vault", "data"])
@pytest.mark.parametrize("job", [backfill, rehidden], ids=["names_backfill", "rehidden_sweep"])
def test_bld_f121_neither_job_changes_anything_with_another_key(
    hdb: Any, r8: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, job: Any, wrong: str
) -> None:
    db = hdb
    caplog.set_level(logging.DEBUG)
    iid, mids, numbers, texts = three(db, r8)
    tables = ("hidden_details", "idea_words_sealed", "idea_messages", "audit_log", "pseudonym_vault")

    def rows() -> list[int]:
        return [count(db, f"SELECT count(*) AS n FROM {t}") for t in tables]  # noqa: S608 (fixed names)

    before, real, other_key = rows(), crypto._raw_key, "another-key-" * 4
    with r8.context() as other:
        other.setattr(crypto, "_raw_key", lambda kind="data": other_key if kind == wrong else real(kind))
        with pytest.raises(LookupError, match=f"^{keys.WRONG_KEY}$"):
            job.run(db, {"ideas": [iid]})
        job.run(db, {"ideas": [str(uuid.uuid4())]})  # nothing is stored on it: nothing to open
    assert [masked_message(db, m) for m in mids] == texts
    assert rows() == [*before[:3], before[3] + 1, before[4]]  # the second run's own audit row
    (line,) = [r for r in caplog.records if r.getMessage() == "hide.wrong_key"]
    assert line.fields == {"key_code": wrong, "checked_count": 3}

    assert job.run(db, {"ideas": [iid]})["failed"] == 0  # with the right key again
    assert (numbers[0] in masked_message(db, mids[0])) is (job is rehidden)


@pytest.mark.parametrize("opens", [0, 1, 2])
def test_bld_f121_one_text_that_opens_among_the_oldest_and_the_newest_is_enough(
    hdb: Any, monkeypatch: pytest.MonkeyPatch, opens: int
) -> None:
    """A server whose key was changed while it ran has texts of both keys: the pass reads what opens and counts the rest."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code)
    mids = [message(db, iid, uid, f"The form came back {n} times", seq=n)[0] for n in (1, 2, 3)]
    for n, mid in enumerate(mids):  # each is written again, so they keep their order by age
        row = db.execute(
            "SELECT text_encrypted FROM idea_words_sealed WHERE source_id = %s", (mid,)
        ).fetchone()
        db.execute(SPOILED["words"], (row["text_encrypted"] if n == opens else ONE_BYTE, mid))
    monkeypatch.setattr(keys, "SAMPLE", 1)
    if opens == 1:  # neither the oldest nor the newest
        with pytest.raises(LookupError, match=keys.WRONG_KEY):
            backfill.run(db, {"ideas": [iid]})
    else:
        assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=1, unreadable=2)


# ---- what is left of a detail that starts inside another -----------------------------------------------------------


@pytest.mark.parametrize("found_by", ["gatekeeper", "reviewer"])
def test_bld_f121_a_copy_that_showed_the_rest_of_a_hidden_detail_is_written_again(
    hdb: Any, found_by: str
) -> None:
    """The person shows a name, and the gatekeeper or the desk hid a detail that starts inside it. Until BLD-F121 the copy
    others read left that row out, so its end showed. The pass puts its copy right. It finds "Ramesh" beside "Verma, Pune"
    (BLD-C270) and leaves it: the person shows it, so it is no new detail in their list, and no other copy loses it."""
    db = hdb
    uid, code = person(db)
    iid = idea(db, code, title="Ramesh called again")
    text = "Ramesh Verma, Pune called the branch again"
    mid, _ = message(db, iid, uid, text)
    name, place = "Ramesh Verma", "Verma, Pune"
    shown = desk._new_detail(db, iid, "message", mid, 0, len(name), "name", name, "patterns")
    show(db, iid, str(shown["id"]), reason="made_up_example", by=uid)
    at = text.index(place)
    desk._new_detail(db, iid, "message", mid, at, at + len(place), "name", place, found_by)
    db.execute(
        "UPDATE idea_messages SET text_encrypted = %s WHERE id = %s",
        (seal_text("idea_messages", "text_encrypted", mid, text), mid),
    )

    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=1)

    others = f"{name}{mask('name', place)} called the branch again"
    assert masked_message(db, mid) == others
    assert own_words(db, "message", mid, idea_uuid=iid) == text
    rows = {text[d["span_start"] : d["span_end"]]: d["state"] for d in details_for(db, iid, "message", mid)}
    assert rows == {name: "shown", place: "hidden"}
    title = db.execute("SELECT title FROM ideas WHERE id = %s", (iid,)).fetchone()["title"]
    assert title == "Ramesh called again"
    assert backfill.run(db, {"ideas": [iid]}) == pass_counts(texts=1) and masked_message(db, mid) == others
