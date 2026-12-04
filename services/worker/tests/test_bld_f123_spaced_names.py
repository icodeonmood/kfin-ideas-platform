"""BLD-F123: a file's name and what follows the host in a link are read with "_" and "-" as the spaces they stand for, and a
file's name with "." too (L-HIDE.files, non-negotiable 4): "Sunita_Joshi_ABCPK1234F.pdf" hides what "Sunita Joshi
ABCPK1234F.pdf" hides, and keeps the characters round it. A name with no customer's detail in it reads as it did. Made-up
values only."""

from __future__ import annotations

import random

import pytest

from hide import detect, links
from hide.core import layout
from hide.files import asked_of

NAME = "Sunita Joshi"
SITE = "https://intranet.kfintech.example"


def shown(name: str) -> str:
    """The name or the address as everyone else gets it."""
    rows = [
        {"id": str(i), "span_start": f.start, "span_end": f.end, "masked": detect.mask(f.kind, f.value),
         "state": "hidden"}
        for i, f in enumerate(links.find(None, name))
    ]  # fmt: skip
    return layout(name, rows)[0]


# ---- what the rules find in it ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("sep", ["_", "-", ".", "+", "%20", "__"])
@pytest.mark.parametrize("number", ["ABCPK1234F", "9876543210"])
def test_bld_f123_a_name_beside_a_number_hides_however_its_words_are_joined(sep: str, number: str) -> None:
    masked = detect.mask(detect.pattern_finds(number)[0].kind, number)
    joined = sep.join([*NAME.split(), number, "form"]) + ".pdf"
    assert shown(joined) == sep.join(["Name ••••hi", masked, "form"]) + ".pdf"
    # The value is the one typed in the idea's other texts.
    assert {" ".join(f.value.split()) for f in links.find(None, joined)} == {NAME, number}
    first = sep.join(["form", number, *NAME.split()]) + ".pdf"
    assert shown(first) == sep.join(["form", masked, "Name ••••hi"]) + ".pdf"  # never the file's ending


def test_bld_f123_a_name_the_tables_do_not_know_hides_as_it_does_with_spaces() -> None:
    assert shown("Anbuselvan_Ponnusamy_9876543210.pdf") == "Name ••••my_Phone ••••10.pdf"


@pytest.mark.parametrize(
    ("address", "masked"),
    [
        ("/KYC/Sunita_Joshi/9876543210", "/KYC/Name ••••hi/Phone ••••10"),
        ("/forms/sunita-joshi?pan=ABCPK1234F", "/forms/Name ••••hi?pan=PAN ••••4F"),
        ("/q?for=Sunita%5FJoshi&m=9876543210", "/q?for=Name ••••hi&m=Phone ••••10"),
    ],
)
def test_bld_f123_a_name_in_a_links_path_or_query_hides_too(address: str, masked: str) -> None:
    assert shown(f"{SITE}{address}") == f"{SITE}{masked}"


@pytest.mark.parametrize(
    "address",
    [
        "https://sunita-joshi.example.org/9876543210",
        "https://x.example/go?to=https%3A%2F%2Fsunita-joshi.example.org%2Fa",
    ],
)
def test_bld_f123_a_host_is_read_as_it_is_typed(address: str) -> None:
    assert all("sunita joshi" not in text for text, _ in links._readings(address))


def test_bld_f123_an_email_stays_one() -> None:
    (f,) = links.find(None, "form_asha_k.verma-40@example.org list.pdf")
    assert (f.kind, f.value) == ("email", "form_asha_k.verma-40@example.org")


def test_bld_f123_a_masked_name_reads_the_same_the_second_time() -> None:
    for name in (
        "Sunita_Joshi_ABCPK1234F_form.pdf",
        "form-9876543210-Sunita-Joshi.pdf",
        "folio_41255577_Asha_Patil.jpg",
    ):
        once = shown(name)
        assert "••••" in once and links.find(None, once, masked=True) == []


# ---- a value that is hidden already ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "written", ["Sunita_Joshi", "sunita-joshi", "Sunita.Joshi", "Sunita%20Joshi", "SUNITA__JOSHI"]
)
def test_bld_f123_a_hidden_value_is_found_however_its_words_are_joined(written: str) -> None:
    for name in (f"{written}.pdf", f"KYC_{written}_v2.pdf", f"2026-11-30_{written}.jpeg"):
        ((s, e),) = links.value_places(name, NAME)
        assert name[s:e] == written and links.same_value(NAME, written)
    assert links.value_places("Sunita_Joshipura.pdf", NAME) == []
    ((s, e),) = links.value_places("KYC_Sunita_Joshi.pdf", "Joshi")
    assert (s, e) == (11, 16)


@pytest.mark.parametrize(
    ("value", "names"),
    [
        (NAME, ["_Sunita Joshi.pdf", "Sunita_Joshi_.pdf", "Sunita Joshi_ form.pdf", "Sunita _Joshi.pdf", "__Sunita_Joshi.pdf"]),
        ("Anne-Marie Joshi", ["Anne-Marie_Joshi.pdf", "KYC_Anne-Marie Joshi_v2.pdf", "Anne-Marie Joshi.pdf"]),
        ("Sharma-ji", ["Sharma-ji_form.pdf", f"{SITE}/forms/Sharma-ji_form", f"{SITE}/q?for=_Sharma-ji_"]),
        ("A. K. Sharma", ["A._K._Sharma.pdf", "KYC_A. K. Sharma_.pdf"]),
        ("Dr. Ramesh Verma", ["Dr._Ramesh_Verma.pdf"]),
    ],
)  # fmt: skip
def test_bld_f123_a_hidden_value_is_found_beside_a_stray_underscore_and_with_its_own_hyphen_or_dot(
    value: str, names: list[str]
) -> None:
    """Lane B's read."""
    for name in names:
        ((s, e),) = links.value_places(name, value)
        assert " ".join(name[s:e].replace("_", " ").split()) == value
        (f,) = links.find(None, name, known={value: ("name", "reviewer")})
        assert (f.start, f.end) == (s, e)


def test_bld_f123_the_ending_of_a_file_beside_a_hidden_number_is_no_name() -> None:
    shows = shown("Jaipur_Branch_Report-Q3-2026-141314598.eml")
    assert shows.endswith("Account ••••98.eml")


def test_bld_f123_the_gatekeeper_reads_the_names_words() -> None:
    assert (
        asked_of("KYC_Sunita-Joshi.v2.pdf", [("page 1", "It came back.")])
        == "KYC Sunita Joshi v2.pdf\n\nIt came back."
    )


# ---- a name with no customer's detail in it ------------------------------------------------------------------------------

DATES = [
    "2026-11-30",
    "30-11-2026",
    "30.11.2026",
    "20261130",
    "2026_11_30",
    "30-Nov-26",
    "FY2026-27",
    "Q3-2026",
    "01-04-2026",
]
WHAT = [
    [
        "SIP Mandate Form",
        "Nominee Change Request",
        "KYC Update",
        "Form 15G",
        "FATCA Declaration",
        "Redemption Slip",
    ],
    [
        "Phone Update Steps",
        "PAN Update Process",
        "Demat SOP",
        "Call Centre Script",
        "Mobile App Feedback",
        "Bank List",
    ],
    [
        "Axis Bluechip Fund",
        "Groww Nifty 50 Index",
        "HDFC Liquid Direct",
        "Nippon India Small Cap",
        "Mirae Asset ELSS",
    ],
    [
        "Jaipur Branch Report",
        "Vizag Branch TAT",
        "Hyderabad HO Budget",
        "Branch 112 Pending Cases",
        "Pune Camp Photos",
    ],
    ["Meera Joshi Leave Plan", "Ravi Kumar Review Notes", "Priya Standup Notes", "Asha Verma Training Deck"],
    [
        "INC0012345 RCA",
        "JIRA 4521 Release Notes",
        "Ticket 88231 Log",
        "ARN 101234 Empanelment",
        "SEBI Circular 112",
    ],
    [
        "Screenshot",
        "WhatsApp Image",
        "Scan 0001",
        "IMG",
        "PXL",
        "Error Log",
        "Weekly Report",
        "Minutes of Meeting",
    ],
]
TIMES = ["10-15-00", "101500", "10.15.00", "141314598", "WA0012", "at 10.15"]
LAST = ["final", "final v2", "v1.3", "(1)", "copy", "draft", "signed", "0001", "rev 3"]


def ordinary(r: random.Random) -> str:
    words = [r.choice(r.choice(WHAT))]
    if r.random() < 0.6:
        words.insert(r.choice([0, 1]), r.choice(DATES))
    if r.random() < 0.3:
        words.append(r.choice(TIMES))
    if r.random() < 0.6:
        words.append(r.choice(LAST))
    joins = [r.choice("_-."), r.choice("_- ")]
    return joins[0].join(w.replace(" ", r.choice(joins)) for w in words) + r.choice(
        [".pdf", ".xlsx", ".jpg", ".eml"]
    )


def test_bld_f123_an_ordinary_name_reads_as_it_did() -> None:
    """Forms, fund houses, schemes, branches, colleagues, dates, camera names and screenshots."""
    r = random.Random(123)
    names = {ordinary(r) for _ in range(600)}
    assert len(names) > 500
    assert [n for n in names if shown(n) != n and not detect.find(None, n)] == []


@pytest.mark.parametrize(
    "name",
    [
        "PXL_20261130_141314598.jpg",
        "IMG-20261130-WA0012.jpg",
        "PXL_2026-11-30_688729950_1.jpg",
        "v1.3_30.11.2026.pdf",
    ],
)
def test_bld_f123_the_numbers_of_a_camera_or_a_date_are_never_joined(name: str) -> None:
    """With a space between them, the date and the time of a picture read as one account number."""
    assert links.find(None, name) == []
