"""BLD-F122 against a migrated test database: a value hidden on an idea after a file or a link was added to it is masked in
the file's name, and in the link's address and name, for everyone but the person who added the link (L-HIDE.rules/6 and /7,
L-HIDE.files, DEC-103, non-negotiable 4). The file itself opens as before once it has been read for the value
(DEC-107, BLD-B296). The gatekeeper reads a new file's name with its text. Values are made up for each test."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import quote, quote_plus

import pytest

from attachments import clamav, look
from attachments import files as F
from attachments.extract import Extracted
from convo.messages import send
from hide import HideError, desk_hide, hide_again, recheck, show
from hide import detect as hide_detect
from hide.core import details_for
from hide.detect import mask
from tests import files as make
from tests import helpers
from tests.test_bld_f119_hindi_numbers import digits
from tests.test_bld_f121_masked_copies_db import NAME, a_file, name_of, rows_of
from tests.test_bld_f121_stored_texts_db import ONE_BYTE, SITE, SPOILED
from tests.test_c264_hide_again_db import REASON, _detail, _shown_in_message
from tests.test_hide_store import hdb, idea, made_up_name, masked_message, message, person

pytestmark = pytest.mark.stack

__all__ = ["hdb"]  # the fixture, used by name


def finds(monkeypatch: pytest.MonkeyPatch, name: str) -> list[str]:
    """The gatekeeper names `name` wherever it reads it. Returns what it was asked about."""
    asked: list[str] = []

    def gatekeeper_finds(_conn: Any, text: str, _scope: str) -> hide_detect.Gate:
        asked.append(text)
        places = hide_detect.occurrences(text, name)
        return hide_detect.Gate(
            [hide_detect.Found(s, e, "name", name, "gatekeeper") for s, e in places], checked=True
        )

    monkeypatch.setattr(hide_detect, "gatekeeper_finds", gatekeeper_finds)
    return asked


class World:
    """A shared idea with a sharer, someone on its crew and a reviewer, and a customer's name nobody has hidden yet."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self.uid, self.code = person(db)
        self.crew, self.crew_code = person(db)
        self.reviewer, _ = person(db)
        self.iid = idea(db, self.code, shared=True)
        db.execute(
            "INSERT INTO crew_members (idea_uuid, contributor_code, role, via) VALUES (%s, %s, 'crew', 'teamup')",
            (self.iid, self.crew_code),
        )
        self.call_them(made_up_name())

    def call_them(self, name: str) -> None:
        self.name, self.masked = name, mask("name", name)

    def file(self, name: str) -> str:
        return a_file(self.db, self.iid, self.uid, self.code, name, hide=False)

    def link(self, address: str) -> str:
        return str(F.accept_link(self.db, user_id=self.uid, url=address, idea_id=self.iid)["id"])

    def names_link(self) -> tuple[str, str]:
        """A link with the name in its path and in its query, written two ways. Returns (its id, its address)."""
        typed = f"{SITE}/clients/{quote(self.name)}/form?for={quote_plus(self.name)}&web=1"
        return self.link(typed), typed

    def reads(self, att: str, who: str) -> dict[str, Any]:
        """The file or the link as this person gets it."""
        return F.get_item(self.db, att, who)

    def left(self) -> list[str]:
        """Where the name can still be read in clear, in any way it was written."""
        written = {self.name, quote(self.name), quote_plus(self.name)}
        return [where for w in written for where in helpers.tables_containing(self.db, w)]


@pytest.fixture
def w(hdb: Any) -> World:
    return World(hdb)


# ---- the three ways a value is hidden later --------------------------------------------------------------------------


def hide_this(w: World, _mp: pytest.MonkeyPatch) -> tuple[str, Callable[[], object]]:
    """A name no rule finds, with no detail beside it. A reviewer selects it."""
    mid, _ = message(w.db, w.iid, w.uid, f"The form of {w.name} came back twice")
    at = masked_message(w.db, mid).index(w.name)
    return mid, lambda: desk_hide(
        w.db, w.iid, source_kind="message", source_id=mid, start=at, end=at + len(w.name), by=w.reviewer
    )


def hide_it(w: World, _mp: pytest.MonkeyPatch) -> tuple[str, Callable[[], object]]:
    """The person showed it, and hides it again."""
    mid, hid = _shown_in_message(w.db, w.iid, w.uid, w.name, "name")
    return mid, lambda: hide_again(w.db, w.iid, hid, by=w.uid)


def found_later(w: World, mp: pytest.MonkeyPatch) -> tuple[str, Callable[[], object]]:
    """Written with the assistant off. The gatekeeper reads it when it is back."""
    mid, _ = message(w.db, w.iid, w.uid, f"The form of {w.name} came back twice")
    finds(mp, w.name)
    return mid, lambda: recheck.run(
        w.db, {"idea_uuid": w.iid, "source": "message", "source_id": mid, "by": w.uid}
    )


WAYS = {"reviewer": hide_this, "patterns": hide_it, "gatekeeper": found_later}


def look_through(w: World, mp: pytest.MonkeyPatch, *files: str) -> None:
    """The crew have none of these files after the hide, until each has been read for the name (BLD-B296). Their text does
    not have it."""
    mp.setattr(F.store, "get", lambda *_: make.pdf(["A page"]))
    mp.setattr(F, "_extract", lambda *_: Extracted(pieces=[("page 1", "A page")], pages=1, kind="pdf"))
    for att in files:
        with pytest.raises(F.FileRefused):
            w.reads(att, w.crew)
        assert look.look(w.db, att) == "checked"


@pytest.mark.parametrize("found_by", WAYS)
def test_bld_f122_a_name_hidden_later_is_masked_in_the_names_of_files_and_in_links(
    w: World, monkeypatch: pytest.MonkeyPatch, found_by: str
) -> None:
    mid, hide = WAYS[found_by](w, monkeypatch)
    form, other = w.file(f"{w.name} form.pdf"), w.file("R07 list.pdf")
    link, typed = w.names_link()
    before = w.reads(form, w.crew)
    assert before["name"] == f"{w.name} form.pdf" and w.reads(link, w.crew)["url"] == typed

    hide()

    assert w.name not in masked_message(w.db, mid)
    look_through(w, monkeypatch, form, other)
    for who in (
        w.crew,
        w.uid,
    ):  # the name a file was added with is not kept, so its masked copy is everyone's
        assert w.reads(form, who) == {
            **before,
            "name": f"{w.masked} form.pdf",
        }  # it opens as it did (DEC-107)
    assert w.reads(other, w.crew)["name"] == "R07 list.pdf"
    seen = w.reads(link, w.crew)
    assert seen["url"] == f"{SITE}/clients/{w.masked}/form?for={w.masked}&web=1"
    assert seen["name"] == f"{SITE.removeprefix('https://')}/clients/{w.masked}/form"
    assert w.reads(link, w.uid)["url"] == typed  # they typed it
    assert w.left() == []

    in_place = [("name", w.masked, "hidden", None, found_by)]
    assert rows_of(w.db, w.iid, "file", f"{form}:name") == ([] if found_by == "patterns" else in_place)
    places = rows_of(w.db, w.iid, "file", f"{link}:name")
    assert [(k, m, s, by) for k, m, s, _, by in places] == [("name", w.masked, "hidden", found_by)] * 2
    assert all(at is not None for *_, at, _ in places)


def test_bld_f122_a_number_is_found_however_the_name_or_the_address_writes_it(w: World) -> None:
    """With no word beside it no rule takes it for a phone."""
    number = f"41{digits(6)}10"
    spaced = f"{number[:5]} {number[5:]}"
    mid, _ = message(w.db, w.iid, w.uid, f"The slip says {number} on top")
    form, link = w.file(f"slip {spaced}.pdf"), w.link(f"{SITE}/slips/{quote(spaced)}")
    at = masked_message(w.db, mid).index(number)
    desk_hide(
        w.db, w.iid, source_kind="message", source_id=mid, start=at, end=at + len(number), by=w.reviewer
    )
    assert number not in name_of(w.db, form) and spaced not in name_of(w.db, form)
    assert quote(spaced) not in w.reads(link, w.crew)["url"] and quote(spaced) not in name_of(w.db, link)
    assert "••••10" in name_of(w.db, form) and "••••10" in name_of(w.db, link)


# ---- "Show it" afterwards ----------------------------------------------------------------------------------------------


def test_bld_f122_show_it_in_the_message_leaves_the_other_copies_masked_as_for_any_sweep(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    mid, hide = found_later(w, monkeypatch)
    form, (link, typed) = w.file(f"{w.name} form.pdf"), w.names_link()
    hide()
    masked = w.reads(link, w.crew)

    hid = str(_detail(w.db, w.iid, "name", mid)["id"])
    show(w.db, w.iid, hid, reason=REASON, by=w.uid)
    assert w.name in masked_message(w.db, mid)
    assert name_of(w.db, form) == f"{w.masked} form.pdf" and w.reads(link, w.crew) == masked

    hide_again(w.db, w.iid, hid, by=w.uid)
    assert w.left() == [] and w.reads(link, w.crew) == masked
    assert len(rows_of(w.db, w.iid, "file", f"{form}:name")) == 1

    # A place in the link has its own "Show it", for the address and for the name made from it.
    in_path, in_query = details_for(w.db, w.iid, "file", f"{link}:name")
    show(w.db, w.iid, str(in_path["id"]), reason=REASON, by=w.uid)
    seen = w.reads(link, w.crew)
    assert seen["url"] == typed.replace(quote_plus(w.name), w.masked)
    assert seen["name"].endswith(f"/clients/{quote(w.name)}/form")
    hide_again(w.db, w.iid, str(in_path["id"]), by=w.uid)
    assert w.reads(link, w.crew) == masked and str(in_query["state"]) == "hidden"


def test_bld_f122_hide_it_masks_the_persons_other_shown_links_and_leaves_a_colleagues(w: World) -> None:
    """A link is the person's who added it (lane C)."""
    db = w.db
    w.call_them(NAME)  # the rules find it in an address
    mid, hid = _shown_in_message(db, w.iid, w.uid, w.name, "name")
    address = f"{SITE}/clients/{quote(w.name)}?folio=41255577/89"
    mine, theirs = w.link(address), w.link(address)
    db.execute(
        "UPDATE attachments SET uploaded_by_user = %s, uploaded_by_code = %s WHERE id = %s",
        (w.crew, w.crew_code, theirs),
    )
    shown = {}
    for att, who in ((mine, w.uid), (theirs, w.crew)):
        shown[att] = str(_detail(db, w.iid, "name", f"{att}:name")["id"])
        if who != w.uid:
            with pytest.raises(HideError) as refused:
                show(db, w.iid, shown[att], reason=REASON, by=w.uid)
            assert refused.value.status == 404
        show(db, w.iid, shown[att], reason=REASON, by=who)
        assert quote(w.name) in name_of(db, att)

    hide_again(db, w.iid, hid, by=w.uid)

    assert w.name not in masked_message(db, mid)
    assert w.masked in name_of(db, mine) and quote(w.name) in name_of(db, theirs)
    assert str(_detail(db, w.iid, "name", f"{mine}:name")["state"]) == "hidden"
    assert str(_detail(db, w.iid, "name", f"{theirs}:name")["state"]) == "shown"


def test_bld_f122_the_desks_hide_wins_over_a_link_the_person_shows(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = w.db
    w.call_them(NAME)  # the rules find it in an address
    _, hide = hide_this(w, monkeypatch)
    link = w.link(f"{SITE}/clients/{quote(w.name)}?folio=41255577/89")
    hid = str(_detail(db, w.iid, "name", f"{link}:name")["id"])
    show(db, w.iid, hid, reason=REASON, by=w.uid)
    assert quote(w.name) in name_of(db, link)

    hide()

    assert w.masked in name_of(db, link) and quote(w.name) not in w.reads(link, w.crew)["url"]
    row = _detail(db, w.iid, "name", f"{link}:name")
    assert (str(row["id"]), row["state"], row["found_by"]) == (hid, "hidden", "reviewer")
    with pytest.raises(HideError) as refused:
        show(db, w.iid, hid, reason=REASON, by=w.uid)
    assert refused.value.status == 403


def test_bld_f122_a_link_whose_address_will_not_open_is_masked_in_its_name(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, hide = hide_this(w, monkeypatch)
    link, _ = w.names_link()
    w.db.execute(SPOILED["address"], (ONE_BYTE, link))
    hide()
    assert name_of(w.db, link).endswith(f"/clients/{w.masked}/form") and w.left() == []
    assert rows_of(w.db, w.iid, "file", f"{link}:name") == [("name", w.masked, "hidden", None, "reviewer")]


# ---- the gatekeeper reads a new file's name ----------------------------------------------------------------------------


@pytest.fixture
def stood_in(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """The store, the virus scan and the sandbox: each file has the text given last."""
    kept: dict[str, bytes] = {}
    said = [""]
    monkeypatch.setattr(F.store, "put", lambda _bucket, key, data: kept.__setitem__(key, data))
    monkeypatch.setattr(F.store, "get", lambda _bucket, key: kept[key])
    monkeypatch.setattr(F.store, "delete", lambda _bucket, _key: None)
    monkeypatch.setattr(F.clamav, "scan_bytes", lambda _data, timeout=60.0: clamav.ScanResult(True, None))
    monkeypatch.setattr(
        F, "_extract", lambda *_: Extracted(pieces=[("page 1", said[0])], pages=1, kind="pdf")
    )

    def text(of: str) -> None:
        said[0] = of

    return text


def added(w: World, name: str) -> str:
    """A file added and checked. Returns its id."""
    data = make.pdf(["A page"])
    att = str(F.accept(w.db, user_id=w.uid, name=name, data=data, idea_id=w.iid)["id"])
    w.db.execute("DELETE FROM jobs WHERE payload->>'attachment_id' = %s", (att,))
    F.check(w.db, att)
    return att


def test_bld_f122_the_gatekeeper_reads_a_new_files_name_with_its_text(
    w: World, monkeypatch: pytest.MonkeyPatch, stood_in: Callable[[str], None]
) -> None:
    """A name found in the file's name alone is no detail in the file: it opens as any checked file does (DEC-107)."""
    asked = finds(monkeypatch, w.name)
    stood_in("The form came back twice.")
    att = added(w, f"{w.name} form.pdf")
    assert asked == [f"{w.name} form.pdf\n\nThe form came back twice."]  # one call, as before
    item = w.reads(att, w.crew)
    assert (item["name"], item["state"], item["customer_detail"]) == (
        f"{w.masked} form.pdf",
        "checked",
        False,
    )
    assert rows_of(w.db, w.iid, "file", f"{att}:name") == [("name", w.masked, "hidden", None, "gatekeeper")]
    assert details_for(w.db, w.iid, "file", att) == [] and w.left() == []
    audit = w.db.execute(
        "SELECT after FROM audit_log WHERE entity = %s AND action = 'hide.detected' ORDER BY id DESC LIMIT 1",
        (f"idea:{w.iid}",),
    ).fetchone()["after"]
    assert audit["source_id"] == f"{att}:name" and audit["found_by"] == {"gatekeeper": 1}


def test_bld_f122_a_name_the_gatekeeper_finds_in_the_text_is_masked_in_the_files_name_too(
    w: World, monkeypatch: pytest.MonkeyPatch, stood_in: Callable[[str], None]
) -> None:
    finds(monkeypatch, w.name)
    text = f"Page one. The form of {w.name} came back."
    stood_in(text)
    att = added(w, f"{w.name} form.pdf")
    assert (name_of(w.db, att), w.reads(att, w.uid)["state"]) == (f"{w.masked} form.pdf", F.CUSTOMER_DETAIL)
    (row,) = details_for(w.db, w.iid, "file", att)
    assert (
        text[row["span_start"] : row["span_end"]] == w.name
    )  # its place in the file's text, not after the name


@pytest.mark.parametrize("quoted", ["{name}, {phone}", None])
def test_bld_f122_a_name_the_files_text_hides_beside_a_number_is_masked_in_the_files_name_too(
    w: World, monkeypatch: pytest.MonkeyPatch, stood_in: Callable[[str], None], quoted: str | None
) -> None:
    """Quoted together with the number, or found beside it by the rules alone, it is not in the file's name as it was quoted
    (lane A). What is found in a file stays in the file: the idea's other texts are as they were."""
    w.call_them(NAME)
    phone = digits(8, "6789") + "10"
    finds(monkeypatch, quoted.format(name=w.name, phone=phone) if quoted else "Nobody")
    other, _ = message(w.db, w.iid, w.uid, f"{w.name} is an example", gatekeeper=False)
    stood_in(f"{w.name}, {phone} called.")
    att = added(w, f"{w.name} form.pdf")
    assert name_of(w.db, att) == f"{w.masked} form.pdf"
    assert {str(d["masked"]) for d in details_for(w.db, w.iid, "file", att)} == {
        w.masked,
        mask("phone", phone),
    }
    assert masked_message(w.db, other) == f"{w.name} is an example"


def test_bld_f122_a_file_with_no_text_is_not_asked_about(
    w: World, monkeypatch: pytest.MonkeyPatch, stood_in: Callable[[str], None]
) -> None:
    """The rules alone read its name, as before."""
    asked = finds(monkeypatch, w.name)
    stood_in(" \n ")
    att = added(w, f"{w.name} form.pdf")
    assert asked == [] and name_of(w.db, att) == f"{w.name} form.pdf"


# ---- the order of the locks --------------------------------------------------------------------------------------------


def test_bld_f122_a_message_with_a_file_locks_the_files_row_after_hides_lock(
    w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sweep and the file check take hide's lock and then the file's row. The message took the row first and waited for
    hide's lock while the gatekeeper read its words, so the two could wait for each other."""
    from hide import core as hide_core

    db = w.db
    asked = finds(monkeypatch, w.name)
    db.execute("UPDATE ideas SET shared_at = now() WHERE id = %s", (w.iid,))
    att = w.file("calls.pdf")
    db.execute("UPDATE attachments SET purpose = 'conversation' WHERE id = %s", (att,))
    ref = str(db.execute("SELECT idea_id FROM ideas WHERE id = %s", (w.iid,)).fetchone()["idea_id"])
    order: list[str] = []
    lock, execute = hide_core.lock, db.execute

    def hides(conn: Any, idea_uuid: str) -> None:
        order.append("hide")
        lock(conn, idea_uuid)

    def spied(query: Any, params: Any = None, **kw: Any) -> Any:
        if "FROM attachments" in str(query) and "FOR UPDATE" in str(query):
            order.append("file")
        return execute(query, params, **kw)

    monkeypatch.setattr(hide_core, "lock", hides)
    monkeypatch.setattr(db, "execute", spied)

    out = send(db, ref, w.uid, {"text": "The calls of last week.", "file_ids": [att]})

    assert [f["id"] for f in out["entry"]["files"]] == [att] and len(asked) == 1
    assert order[0] == "hide" and "file" in order
