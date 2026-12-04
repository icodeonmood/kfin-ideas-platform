"""BLD-C264: a long number hidden on an idea is the same number however its copies space it or whatever letter it stands
against, so every sweep and check finds it (`hide.detect.value_pattern`; L-HIDE.rules/7). Made-up numbers only."""

from __future__ import annotations

import itertools

import pytest

from hide.detect import config, known_finds, mask_in, pattern_finds, same_value, value_places
from pii.vectors import build

NUMBER = "9876543210"


@pytest.mark.parametrize(
    "written",
    [NUMBER, "98765 43210", "98765-43210", "9876 543 210", "no9876543210", "9876543210ko", "(9876543210)"],
)
def test_bld_c264_a_long_number_is_found_however_it_is_written(written: str) -> None:
    text = f"Call {written} after 6."
    (place,) = value_places(text, NUMBER)
    found = text[slice(*place)]
    assert (
        "".join(ch for ch in found if ch.isdigit()) == NUMBER and found[0].isdigit() and found[-1].isdigit()
    )
    masked, n = mask_in(text, NUMBER, "Phone ••••10")
    assert (
        n == 1
        and "Phone ••••10" in masked
        and not any(ch.isdigit() for ch in masked.replace("10", "", 1)[:-3])
    )


def test_bld_c264_the_value_may_be_the_one_that_is_spaced() -> None:
    assert value_places(f"no{NUMBER}", "98765 43210") == [(2, 12)]
    assert same_value("98765 43210", NUMBER) and same_value(NUMBER, "98765-43210")
    assert [f.value for f in known_finds("ring 98765-43210", {NUMBER: ("phone", "reviewer")})] == [
        "98765-43210"
    ]


@pytest.mark.parametrize("value", ["41255577/89", "4125557/89"])
def test_bld_c264_a_folio_with_its_part_after_the_slash_counts_as_one_number(value: str) -> None:
    assert len(value_places(f"folio{value} came back", value)) == 1
    assert value_places(f"folio {value}7 came back", value) == []


@pytest.mark.parametrize(
    "text",
    [
        "Call 19876543210 today",  # inside a longer number
        "Call 98765432101 today",
        "Worth ₹9,87,65,43,210 a year",  # an amount
        "On 98/76/54/32/10",
    ],
)
def test_bld_c264_another_number_is_not_this_one(text: str) -> None:
    assert value_places(text, NUMBER) == []


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("250000", "It costs Rs250000 a year"),  # short numbers match as whole words, as before
        ("250000", "It costs 25 0000 a year"),
        ("ABCPK1234F", "panABCPK1234F came"),  # a PAN has letters
        ("ABCPK1234F", "ABCPK 1234 F came"),
        ("Asha Verma", "AshaVerma came"),
    ],
)
def test_bld_c264_everything_else_still_matches_as_whole_words(value: str, text: str) -> None:
    assert value_places(text, value) == []
    assert value_places(f"It is {value} again", value) == [(6, 6 + len(value))]


# ---- the rule: a value always finds itself, whatever its shape (lanes A and B's read) -------------------------

GAPS = ("", " ", "-", " - ")
NUMBERS = [  # a phone with its country code, an account, a folio with one or two digits after its "/"
    [*plus, *digits, *part]
    for plus in ([], ["+"])
    for digits in (["9198", "76543210"], ["4125", "5577"])
    for part in ([], ["/", "8", "9"], ["/", "8"])
]


def _written(tokens: list[str]) -> list[str]:
    """One number in every way it can be typed: each gap between its pieces, and a hyphen at either end."""
    inside = [
        "".join(itertools.chain.from_iterable(zip(tokens, (*gaps, ""), strict=True)))
        for gaps in itertools.product(GAPS, repeat=len(tokens) - 1)
    ]
    return [*inside, f"-{inside[0]}", f"{inside[0]}-"]


@pytest.mark.parametrize("tokens", NUMBERS, ids="".join)
def test_bld_c264_every_written_form_of_a_number_finds_itself(tokens: list[str]) -> None:
    bare = "".join(tokens)
    for v in _written(tokens):
        text = f"It is {v}, and late"
        places = value_places(text, v)
        assert [text[s:e].strip("-") for s, e in places] == [v.strip("-")], v
        assert value_places(text, bare) == places, v  # the same number typed plainly finds it too
        assert same_value(v, v) and same_value(v, bare) and same_value(bare, v), v
        assert known_finds(text, {v: ("folio", "reviewer")}), v


def test_bld_c264_every_kind_of_value_the_rules_find_is_found_again_in_its_own_text() -> None:
    kinds = set()
    for vector in build(20)["vectors"]:
        for f in pattern_finds(vector["text"]):
            kinds.add(f.kind)
            assert same_value(f.value, f.value), f.kind
            if not vector["id"].startswith(
                "run_into"
            ):  # typed straight into a word, it is no whole word to find
                assert (f.start, f.end) in value_places(vector["text"], f.value), f.kind
    assert kinds == {*config().from_patterns.values(), *(kind for kind, _ in config().extra)}


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("12345678", "Folio 123456789"),
        ("12345678/8", "Folio 12345678/89"),
        ("12345678 / 8", "Folio 12345678 / 89"),
        ("12345678/89", "Folio 12345678 / 8"),
        ("+919876543210", "Call +9198765432101"),
    ],
)
def test_bld_c264_a_gap_never_makes_it_another_number(value: str, text: str) -> None:
    assert value_places(text, value) == [] and not same_value(value, text.split(" ", 1)[1])


# ---- a number inside a longer one, written with gaps (lanes B and E) --------------------------------------------


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("98765432", "Account 1234 9876 5432 10 is closed"),
        ("98765432", "Account 12-9876-5432-10 is closed"),
        # A card in groups of four: half a mask would show part of one number and break another.
        ("12345678", "Card 1234 5678 9012 3456 was declined"),
        ("56789012", "Card 1234 5678 9012 3456 was declined"),
        ("90123456", "Card 1234 5678 9012 3456 was declined"),
        ("90123456", "Card 1234-5678-9012-3456 was declined"),
        ("234567890123", "The ID 2345 6789 0123 4567 was asked for"),
    ],
)
def test_bld_c264_a_number_is_never_found_in_part_of_a_longer_one_written_with_gaps(
    value: str, text: str
) -> None:
    assert value_places(text, value) == []
    assert mask_in(text, value, "Account ••••32") == (text, 0)


@pytest.mark.parametrize(
    ("value", "text", "found"),
    [
        ("9876543210", "Call +91 98765 43210 today", "98765 43210"),  # the country code
        ("9876543210", "Call 91 9876 5432 10 today", "9876 5432 10"),
        ("9876543210", "Call 98765 43210 2 times", "98765 43210"),
        ("9876543210", "Call 98765 43210 98765 43211", "98765 43210"),  # two phones in a row
        ("9876543211", "Call 98765 43210 98765 43211", "98765 43211"),
        ("9876543210", "Phone ••••11 98765 43210 2 times", "98765 43210"),  # a mask before it is not a number
        ("12345678", "Phone ••••21 1234 5678 2 times", "1234 5678"),
        # A numbered list, or columns pasted from a sheet: a new line or a tab ends a number (lane A).
        ("9876543210", "1 98765 43210\n2 98300 12345", "98765 43210"),
        ("9830012345", "1 98765 43210\n2 98300 12345\n3 late", "98300 12345"),
        ("9876543210", "1\t98765 43210\t98300 12345", "98765 43210"),
        ("9876543210", "Row 12 \n98765 43210 2 times", "98765 43210"),
        ("41255577", "4125 5577\n4125 5588\n4125 5599", "4125 5577"),
        ("41255588", "4125 5577\t4125 5588\t4125 5599", "4125 5588"),
        ("234567890123", "Aadhaar 2345 6789 0123 came", "2345 6789 0123"),
        # Spelled as it was hidden, it is found wherever main finds it.
        ("98765432", "On 12 98765432 10 times", "98765432"),
        ("9876 5432", "On 12 9876 5432 10 times", "9876 5432"),
    ],
)
def test_bld_c264_a_number_beside_another_one_is_still_found(value: str, text: str, found: str) -> None:
    assert [text[s:e] for s, e in value_places(text, value)] == [found]
