"""BLD-C264: a long number hidden on an idea is the same number however its copies space it or whatever letter it stands
against, so every sweep and check finds it (`hide.detect.value_pattern`; L-HIDE.rules/7). Made-up numbers only."""

from __future__ import annotations

import pytest

from hide.detect import known_finds, mask_in, same_value, value_places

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
