"""BLD-B298 part 2 against a migrated test database: the review desk's "Hide this" on a link's address (L-HIDE.rules/7,
S-R2.left/2). The address the desk reads (masked) is the text it selects in. The hide is stored against the address as
typed, as the rules' finds are (BLD-F122): the address and the link's name are masked for everyone but the person who
added it, the same value is masked everywhere else on the idea, however it is written, and the person cannot "Show it"
again (the desk's hide wins, BLD-C066). Synthetic people and made-up names only."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, quote_plus

import pytest

from hide import HideError, desk_hide, show
from tests.test_bld_f121_masked_copies_db import name_of
from tests.test_bld_f122_file_names_db import World
from tests.test_c264_hide_again_db import REASON
from tests.test_hide_store import hdb, masked_message, message

__all__ = ["hdb"]  # the fixture, used by name


@pytest.fixture
def w(hdb: Any) -> World:
    return World(hdb)


def _hide_in_address(w: World, link: str, words: str) -> dict[str, Any]:
    """The reviewer selects `words` in the address as everyone but the person who added it reads it (the crew's copy is
    the desk's: `masked_address`)."""
    shown = str(w.reads(link, w.crew)["url"])
    at = shown.index(words)
    return desk_hide(
        w.db, w.iid, source_kind="link", source_id=link, start=at, end=at + len(words), by=w.reviewer
    )


def test_L_HIDE_rules_7_BLD_B298_hide_this_in_a_links_address_masks_it_its_name_and_the_value_everywhere(
    w: World,
) -> None:
    mid, _ = message(w.db, w.iid, w.uid, f"The form of {w.name} came back twice")
    link, typed = w.names_link()  # the name in the path ("%20") and in the query ("+"); no rule finds it
    assert quote(w.name) in str(w.reads(link, w.crew)["url"])

    got = _hide_in_address(w, link, quote(w.name))

    assert got["kind"] == "name"
    seen = str(w.reads(link, w.crew)["url"])
    assert quote(w.name) not in seen and quote_plus(w.name) not in seen and w.masked in seen
    assert w.name not in name_of(w.db, link) and quote(w.name) not in name_of(w.db, link)
    assert w.masked in name_of(w.db, link)
    assert w.name not in masked_message(w.db, mid)  # the same value elsewhere on the idea
    assert w.reads(link, w.uid)["url"] == typed  # the person who added it reads what they typed
    assert w.left() == []


def test_L_HIDE_rules_7_BLD_B298_the_person_cannot_show_again_what_the_desk_hid_in_their_link(
    w: World,
) -> None:
    link, _ = w.names_link()
    got = _hide_in_address(w, link, quote(w.name))
    hid = str(got["id"])
    with pytest.raises(HideError) as refused:
        show(w.db, w.iid, hid, reason=REASON, by=w.uid)
    assert refused.value.status == 403
    assert quote(w.name) not in str(w.reads(link, w.crew)["url"])


def test_L_HIDE_rules_7_BLD_B298_hide_this_on_a_link_refuses_what_the_desk_cannot_read(w: World) -> None:
    link, _ = w.names_link()
    shown = str(w.reads(link, w.crew)["url"])
    at = shown.index(quote(w.name))
    end = at + len(quote(w.name))
    with pytest.raises(HideError) as nothing:
        desk_hide(
            w.db, w.iid, source_kind="link", source_id="ATT-2026-999999", start=at, end=end, by=w.reviewer
        )
    assert nothing.value.status == 404
    other = World(w.db)  # a link on another idea is not this idea's
    theirs, _ = other.names_link()
    with pytest.raises(HideError) as elsewhere:
        desk_hide(w.db, w.iid, source_kind="link", source_id=theirs, start=at, end=end, by=w.reviewer)
    assert elsewhere.value.status == 404
    _hide_in_address(w, link, quote(w.name))
    masked = str(w.reads(link, w.crew)["url"])
    at = masked.index(w.masked)
    with pytest.raises(HideError) as twice:
        desk_hide(
            w.db, w.iid, source_kind="link", source_id=link, start=at, end=at + len(w.masked), by=w.reviewer
        )
    assert twice.value.status == 409


def test_L_HIDE_rules_7_BLD_B298_hide_this_in_a_link_refuses_words_too_short_once_decoded(w: World) -> None:
    """Lane C's review: "+a+" is three characters as typed, but "a" decoded, and the decoded words are what the sweep
    masks in every text on the idea, so it is refused as a two-letter selection is (BLD-C066)."""
    mid, _ = message(w.db, w.iid, w.uid, "Branch staff filed a note about a refund")
    before = masked_message(w.db, mid)
    link = w.link("https://forms.example.org/refunds/form?q=refund+a+note&web=1")

    def details() -> int:
        sql = "SELECT count(*) AS n FROM hidden_details WHERE idea_uuid = %s"
        return int(w.db.execute(sql, (w.iid,)).fetchone()["n"])

    held = details()
    shown = str(w.reads(link, w.crew)["url"])
    at = shown.index("+a+")
    with pytest.raises(HideError) as short:
        desk_hide(w.db, w.iid, source_kind="link", source_id=link, start=at, end=at + 3, by=w.reviewer)
    assert (short.value.status, str(short.value)) == (400, "range_invalid")
    assert details() == held
    assert masked_message(w.db, mid) == before
