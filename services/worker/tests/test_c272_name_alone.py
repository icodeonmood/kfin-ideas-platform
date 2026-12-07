"""BLD-C272: the full names inside a longer one the rules found (L-HIDE.detect). The name model reads "Jaipur Sunita Joshi
62…21" as one name, and since BLD-F119 all of it is hidden beside the phone. r8 found "Sunita Joshi" there, and hid it in the
idea's other texts too."""

from __future__ import annotations

import time

import pytest

from hide import detect
from pii.detect import Directory, _lexicon


@pytest.mark.parametrize(
    ("value", "names"),
    [
        ("Jaipur Sunita Joshi", ["Sunita Joshi"]),
        ("Kiran Raxqzv Farhan Qureshi", ["Farhan Qureshi"]),
        ("Ramesh Verma / Sunita Joshi", ["Ramesh Verma", "Sunita Joshi"]),
        # The last two words can be a customer written last name first (BLD-C274).
        ("Sunita Joshi Sunita", ["Sunita Joshi", "Joshi Sunita"]),
        ("jaipur sunita joshi", ["sunita joshi"]),
        ("Jaipur सुनीता जोशी", ["सुनीता जोशी"]),
        ("रवि शर्मा / सुनीता जोशी", ["रवि शर्मा", "सुनीता जोशी"]),
        ("Sunita Joshi आशा", ["Sunita Joshi"]),
        # A customer is written before this one with no comma, or a first name is.
        ("Asha Farhan Qureshi", ["Farhan Qureshi"]),
        (
            "Sunita Joshi Asha Ravi Kumar Sharma",
            # and "Kumar Sharma", the words after the last given name (BLD-C269, part 2, item 175)
            [
                "Sunita Joshi",
                "Asha Ravi Kumar Sharma",
                "Ravi Kumar Sharma",
                "Joshi Asha",
                "Joshi Asha Ravi",
                "Kumar Sharma",
            ],
        ),
        ("आशा रवि शर्मा", ["रवि शर्मा"]),
        ("Ravi Shankar Sharma", ["Shankar Sharma"]),
        # The name is all of it, but for the words after its last given name when they are two (BLD-C269, item 175).
        ("Sunita Joshi", []),
        ("Ravi Kumar Sharma", ["Kumar Sharma"]),
        ("सुनीता जोशी", []),
        # A place, a fund house or a first name alone is never looked for.
        ("Jaipur Sunita", []),
        ("Farhan Qureshi / Asha", ["Farhan Qureshi"]),
        ("Vizag branch", []),
        ("Asha", []),
        ("", []),
    ],
)
def test_bld_c272_the_full_names_inside_a_longer_one(value: str, names: list[str]) -> None:
    assert detect.names_in(value) == names


def test_bld_c272_the_text_itself_is_hidden_as_before() -> None:
    """What the tests in the database start from, read by the real name model."""
    found = detect.find(
        None, "Jaipur Sunita Joshi 6230017121.", gatekeeper=False, directory=Directory().compile()
    )
    assert [f.value for f in found] == ["Jaipur Sunita Joshi", "6230017121"]


@pytest.mark.parametrize(
    ("text", "values"),
    [
        (
            "९१०१३९३८२० Kiran Raxqzv Ravi Kumar Sharma, wait.",
            ["९१०१३९३८२०", "Kiran Raxqzv Ravi Kumar Sharma"],
        ),
        ("ABCPK7780L Sunita Joshi wait.", ["ABCPK7780L", "Sunita Joshi"]),
    ],
)
def test_bld_c272_a_full_name_is_not_cut_in_two(text: str, values: list[str]) -> None:
    """The name model reads the number and "Kiran Raxqzv Ravi Kumar" as one name. "Sharma" was then a detail of its own, and
    no value held "Ravi Kumar Sharma"."""
    found = detect.find(None, text, gatekeeper=False, directory=Directory().compile())
    assert [f.value for f in found] == values
    assert detect.names_in("Kiran Raxqzv Ravi Kumar Sharma") == [
        "Ravi Kumar Sharma",
        "Kumar Sharma",
    ]  # BLD-C269, 175


def test_bld_c272_a_name_inside_one_the_person_shows_is_not_looked_for() -> None:
    """They show "Asha Farhan Qureshi": hiding "Farhan Qureshi" would hide two thirds of it."""
    names = ["Asha Farhan Qureshi", "Farhan Qureshi"]
    assert detect.names_in("Jaipur Asha Farhan Qureshi", ["asha  farhan qureshi"]) == []
    assert detect.names_in("Jaipur Asha Farhan Qureshi", ["Farhan Qureshi"]) == ["Asha Farhan Qureshi"]
    assert detect.names_in("Jaipur Asha Farhan Qureshi", ["Farhan", "Sunita Joshi"]) == names


def test_bld_c272_a_long_list_of_names_is_read_in_a_few_seconds() -> None:
    """A sheet of customers is read under hide's lock. Reading the whole list again for every two names beside each other took
    about half a minute here (lane A)."""
    given, surnames = (sorted(names)[:80] for names in _lexicon())
    people = [f"{g} {s}".title() for g in given for s in surnames][:5000]
    text = "\n".join(["9876543210", *people])
    started = time.monotonic()
    found = detect.people_in(None, text, Directory().compile())
    assert time.monotonic() - started < 15
    assert sum(e - s for s, e in found) > 0.95 * len(text)
