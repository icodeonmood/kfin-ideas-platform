"""BLD-F123 against a migrated test database: a customer's name in "KYC_Sunita_Joshi.pdf", or in a link with "_" for its
spaces, is masked for everyone else when the file or the link is added, by the stored-words pass, by a later hide, and by what
the gatekeeper finds (L-HIDE.files, L-HIDE.rules/6 and /7, DEC-103, non-negotiable 4). Values are made up for each test."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from hide import backfill
from hide.core import details_for
from hide.detect import mask
from tests import helpers
from tests.test_bld_f119_hindi_numbers import digits
from tests.test_bld_f121_masked_copies_db import NAME, name_of, rows_of, title_of
from tests.test_bld_f121_stored_texts_db import SITE
from tests.test_bld_f122_file_names_db import World, added, finds, hide_this, stood_in, w
from tests.test_hide_store import hdb, pass_counts

pytestmark = pytest.mark.stack

__all__ = ["hdb", "stood_in", "w"]  # the fixtures, used by name

JOINS = ["_", "-", "."]


def left(w: World) -> list[str]:
    """Where the name can still be read, with any of the characters people put for its space."""
    return [
        where
        for j in (" ", *JOINS, "%20")
        for where in helpers.tables_containing(w.db, w.name.replace(" ", j))
    ]


@pytest.mark.parametrize("join", JOINS)
def test_bld_f123_a_name_beside_a_number_is_masked_when_the_file_is_added(
    w: World, stood_in: Callable[[str], None], join: str
) -> None:
    w.call_them(NAME)
    pan = "ABCPK" + digits(4) + "F"
    att = added(w, join.join([*w.name.split(), pan, "form"]) + ".pdf")
    for who in (w.crew, w.uid):
        assert w.reads(att, who)["name"] == join.join([w.masked, mask("pan", pan), "form"]) + ".pdf"
    assert helpers.tables_containing(w.db, pan) == []


def test_bld_f123_a_name_in_a_links_path_is_masked_when_the_link_is_added(w: World) -> None:
    w.call_them(NAME)
    phone = digits(8, "6789") + "10"
    typed = f"{SITE}/KYC/{w.name.replace(' ', '_')}/{phone}?web=1"
    att = w.link(typed)
    assert w.reads(att, w.crew)["url"] == f"{SITE}/KYC/{w.masked}/{mask('phone', phone)}?web=1"
    assert w.reads(att, w.uid)["url"] == typed  # they typed it


@pytest.mark.parametrize("join", JOINS)
def test_bld_f123_a_name_hidden_later_is_masked_however_the_files_name_joins_it(
    w: World, monkeypatch: pytest.MonkeyPatch, join: str
) -> None:
    """A name no rule finds, with no detail beside it. A reviewer selects it in a message."""
    _, hide = hide_this(w, monkeypatch)
    joined = w.name.replace(" ", join)
    form, other = w.file(f"KYC{join}{joined}{join}v2.pdf"), w.file(f"KYC{join}R07{join}v2.pdf")
    link = w.link(f"{SITE}/clients/{w.name.replace(' ', '-')}/form")

    hide()

    assert name_of(w.db, form) == f"KYC{join}{w.masked}{join}v2.pdf"
    assert name_of(w.db, other) == f"KYC{join}R07{join}v2.pdf"
    assert name_of(w.db, link).endswith(f"/clients/{w.masked}/form") and left(w) == []
    assert rows_of(w.db, w.iid, "file", f"{form}:name") == [("name", w.masked, "hidden", None, "reviewer")]
    (place,) = details_for(w.db, w.iid, "file", f"{link}:name")
    assert place["state"] == "hidden" and place["span_start"] is not None


def test_bld_f123_the_pass_masks_a_name_r8_left_with_underscores_in_every_copy_once(w: World) -> None:
    db = w.db
    w.call_them(NAME)
    phone = digits(8, "6789") + "10"
    db.execute("UPDATE ideas SET title = %s WHERE id = %s", (f"{w.name} waits", w.iid))
    att = w.file(f"{w.name.replace(' ', '_')}_{mask('phone', phone)}_list.pdf")  # as r8 stored it

    assert backfill.run(db, {"ideas": [w.iid]}) == pass_counts(file_names=1, details=1, other_copies=1)

    assert name_of(db, att) == f"{w.masked}_{mask('phone', phone)}_list.pdf"
    assert title_of(db, w.iid) == f"{w.masked} waits"
    assert backfill.run(db, {"ideas": [w.iid]}) == pass_counts(file_names=1)


@pytest.mark.parametrize("in_text", [True, False])
def test_bld_f123_the_gatekeeper_reads_the_words_of_a_new_files_name(
    w: World, monkeypatch: pytest.MonkeyPatch, stood_in: Callable[[str], None], in_text: bool
) -> None:
    """With spaces in it, so that it names "Sunita Joshi" and not "Sunita_Joshi", which is in none of the other texts."""
    asked = finds(monkeypatch, w.name)
    stood_in(f"The form of {w.name} came back." if in_text else "The form came back.")
    att = added(w, f"KYC_{w.name.replace(' ', '_')}.pdf")
    assert asked[0].startswith(f"KYC {w.name}.pdf\n\nThe form ")
    assert name_of(w.db, att) == f"KYC_{w.masked}.pdf" and left(w) == []
    assert rows_of(w.db, w.iid, "file", f"{att}:name") == [("name", w.masked, "hidden", None, "gatekeeper")]


def test_bld_f123_a_word_beside_a_mask_is_no_name_when_the_new_files_name_is_read_again(
    w: World, monkeypatch: pytest.MonkeyPatch, stood_in: Callable[[str], None]
) -> None:
    """After the file's text is hidden, only what is known is looked for in its name: the rules have read it."""
    finds(monkeypatch, "Nobody")
    stood_in("The form came back.")
    phone = digits(8, "6789") + "10"
    att = added(w, f"{phone}_KYC.pdf")
    assert name_of(w.db, att) == f"{mask('phone', phone)}_KYC.pdf"
