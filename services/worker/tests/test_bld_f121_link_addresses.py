"""BLD-F121: a customer's detail in a link's address is found as the address is typed and as it reads when decoded
(L-HIDE.files, non-negotiable 4). Nothing here opens an address. Made-up numbers and names only."""

from __future__ import annotations

import random
from itertools import pairwise
from typing import Any
from urllib.parse import quote, quote_plus

import pytest

from attachments.files import link_name
from hide import detect, links
from hide.core import layout
from pii.vectors import in_script

PHONE, FOLIO, PAN = "9876543210", "41255577/89", "ABCPK1234F"
SITE = "https://intranet.kfintech.example"


def find(address: str) -> list[detect.Found]:
    return links.find(None, address, gatekeeper=False, names=False)


def shown(address: str) -> str:
    """The address as everyone but the person who added it gets it."""
    rows = [
        {"id": str(i), "span_start": f.start, "span_end": f.end, "masked": detect.mask(f.kind, f.value),
         "state": "hidden"}
        for i, f in enumerate(find(address))
    ]  # fmt: skip
    return layout(address, rows)[0]


# ---- an address decoded once, with the place each character is written at ----------------------------------------


@pytest.mark.parametrize(
    ("address", "text"),
    [
        ("a%20b+c?d+e", "a b c?d e"),
        ("%E0%A5%AF%41", "९A"),
        ("100%", "100%"),
        ("%zz%2", "%zz%2"),
        ("%E0%A5x", "%E0%A5x"),  # half a character
        ("%FF%41%00", "%FFA%00"),  # not UTF-8; and a character the database cannot keep
        ("%252B", "%2B"),  # once only
    ],
)
def test_bld_f121_an_address_is_decoded_once_and_broken_escapes_stay_as_typed(
    address: str, text: str
) -> None:
    got, at = links.decoded(address)
    assert got == text and len(at) == len(got)
    assert at[0][0] == 0 and at[-1][1] == len(address)
    assert all(a[1] == b[0] or a == b for a, b in pairwise(at))  # no character of the address is skipped
    assert all(address[s:e] == ch for (s, e), ch in zip(at, got, strict=True) if e - s == 1 and ch != " ")


# ---- what hides --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "masked"),
    [
        (f"{SITE}/call%20{PHONE}", f"{SITE}/call%20Phone ••••10"),
        (f"{SITE}/q?call+{PHONE}", f"{SITE}/q?call+Phone ••••10"),
        (f"{SITE}/q?p=%2B91+98765+43210", f"{SITE}/q?p=Phone ••••10"),
        (f"{SITE}/call/+919876543210", f"{SITE}/call/Phone ••••10"),
        (f"{SITE}/place/98765+43210", f"{SITE}/place/Phone ••••10"),
        (f"{SITE}/q?p=98765%2043210&x=1", f"{SITE}/q?p=Phone ••••10&x=1"),
        (f"{SITE}/q?p=98765+43210", f"{SITE}/q?p=Phone ••••10"),
        (f"{SITE}/folio%20{quote(FOLIO, safe='')}/form", f"{SITE}/folio%20Folio ••••89/form"),
        (f"{SITE}/q?p={quote(in_script(PHONE))}#top", f"{SITE}/q?p=Phone ••••१०#top"),
        (f"{SITE}/q?pan={PAN}", f"{SITE}/q?pan=PAN ••••4F"),  # as today, with nothing to decode
        (f"{SITE}/sites/ops/sms%20codes.docx?web=1", f"{SITE}/sites/ops/sms%20codes.docx?web=1"),
    ],
)
def test_bld_f121_a_detail_hides_however_the_address_writes_it(address: str, masked: str) -> None:
    assert shown(address) == masked


def test_bld_f121_the_value_is_the_one_the_person_reads() -> None:
    """It is kept under the same tag as in their messages, and is looked for in the idea's other copies."""
    (f,) = find(f"{SITE}/q?p=98765%2043210")
    assert (f.kind, f.value, f.found_by) == ("phone", "98765 43210", "patterns")


def test_bld_f121_the_rows_name_hides_it_too() -> None:
    address = f"{SITE}/calls/{quote('फोन ' + in_script(PHONE))}/list?x=1"
    assert link_name(shown(address), "intranet.kfintech.example").endswith("%20Phone ••••१०/list")


def test_bld_f121_a_name_beside_a_folio_hides_when_the_address_is_encoded() -> None:
    finds = links.find(None, f"{SITE}/q?n={quote_plus(f'Folio {FOLIO} Sunita Joshi')}", gatekeeper=False)
    assert ("name", "Sunita Joshi") in [(f.kind, f.value) for f in finds]


@pytest.mark.parametrize("space", ["%20", "+", " "])
def test_bld_f121_a_value_carried_from_another_text_is_found_however_the_address_writes_it(
    space: str,
) -> None:
    """BLD-C265's values, and the place of one the person shows."""
    address = f"{SITE}/q?n=Sunita{space}Joshi&x=1"
    at = (address.index("Sunita"), address.index("&"))
    (f,) = links.find(None, address, gatekeeper=False, carried={"Sunita Joshi": ("name", "patterns")})
    assert (f.start, f.end, f.value, f.carried) == (*at, "Sunita Joshi", True)
    assert links.value_places(address, "Sunita Joshi") == [at]
    assert links.value_places(address, "Sunita Rao") == []


def test_bld_f121_nothing_is_left_of_a_detail_and_no_escape_is_cut() -> None:
    """2,000 made-up addresses: each find covers whole characters of the address, and what everyone else gets has no
    detail left in it, as it stands or decoded."""
    rnd = random.Random(121)

    def detail() -> str:
        d = "".join(rnd.choice("0123456789") for _ in range(8))
        value = rnd.choice(
            [f"9{d}1", f"9{d[:4]} {d[4:]}1", f"folio {d}/89", f"PAN {PAN}", f"+91 98{d}", f"{d}@mail.example"]
        )
        return in_script(value) if rnd.random() < 0.3 else value

    ways: list[Any] = [quote, quote_plus, lambda t: quote(t, safe=""), lambda t: t.replace(" ", "%20")]
    for _ in range(2000):
        words = [rnd.choice(["ops", "R07", "list", "सूची", "a b", "50%", "x-1"]) for _ in range(3)]
        words.insert(rnd.randrange(4), detail())
        address = f"{SITE}/{rnd.choice(['', 'q?x='])}" + rnd.choice("/&-").join(
            rnd.choice(ways)(w) for w in words
        )
        _, at = links.decoded(address)
        finds = find(address)
        assert finds, address
        assert {f.start for f in finds} <= {s for s, _ in at} and {f.end for f in finds} <= {e for _, e in at}
        assert not find(shown(address)), address
