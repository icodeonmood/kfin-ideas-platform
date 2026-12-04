"""BLD-C270: when the assistant, the desk or the person hides a part of a customer's name, the rest of that name is hidden
with it. Before, "Sunita Joshi called from 98…" with "Joshi" found by the assistant hid "Joshi" and the phone, and "Sunita"
stayed readable: a name that ran into a better find was dropped whole. The rules on the words alone (L-HIDE.detect); the
name model is the real one."""

from __future__ import annotations

import pytest

from hide import detect
from pii.detect import Directory

PEOPLE = Directory().compile()


def hidden(text: str, *, quote: str = "", known: str = "", **more: object) -> str:
    """The text as others read it, each detail as [its words]."""
    at = text.index(quote)
    gate = [detect.Found(at, at + len(quote), "name", quote, "gatekeeper")] if quote else []
    found = detect.find(
        None,
        text,
        gatekeeper=False,
        directory=PEOPLE,
        gate=gate,
        known={known: ("name", "reviewer")} if known else {},
        **more,  # type: ignore[arg-type]
    )
    for f in reversed(found):
        text = f"{text[: f.start]}[{f.value}]{text[f.end :]}"
    return text


@pytest.mark.parametrize(
    ("text", "part", "reads"),
    [
        ("Sunita Joshi called from 9876543210.", "Joshi", "[Sunita] [Joshi] called from [9876543210]."),
        ("Sunita Joshi called from 9876543210.", "Sunita", "[Sunita] [Joshi] called from [9876543210]."),
        ("We told Sunita Joshi to wait.", "Joshi", "We told [Sunita] [Joshi] to wait."),
        (
            "The branch told Ravi Kumar Sharma to wait.",
            "Kumar",
            "The branch told [Ravi] [Kumar] [Sharma] to wait.",
        ),
        ("सुनीता जोशी ने 9876543210 से फोन किया।", "जोशी", "[सुनीता] [जोशी] ने [9876543210] से फोन किया।"),
        ("we told sunita joshi to wait.", "joshi", "we told [sunita] [joshi] to wait."),
    ],
)
def test_bld_c270_the_rest_of_a_name_is_hidden_beside_the_part_that_was_found(
    text: str, part: str, reads: str
) -> None:
    assert hidden(text, quote=part) == reads
    assert hidden(text, known=part) == reads


def test_bld_c270_a_word_the_person_hid_does_not_keep_the_name_beside_it_readable() -> None:
    """The name model reads "Kiran Raxqzv Axis Bank" as one name, with the assistant off too."""
    text = "Kiran Raxqzv Axis Bank folio 1234567/89."
    assert hidden(text) == "[Kiran Raxqzv Axis Bank] folio [1234567/89]."
    assert hidden(text, known="Bank") == "[Kiran Raxqzv Axis] [Bank] folio [1234567/89]."


def test_bld_c270_what_is_no_name_is_not_hidden_with_the_part() -> None:
    """One or two digits, or a word people say beside a number, would be hidden all over the idea (BLD-F119)."""
    assert hidden("Mrs Sunita 89 called from 9876543210.", quote="Sunita") == (
        "Mrs [Sunita] 89 called from [9876543210]."
    )
    assert hidden("Customer Sunita Joshi called.", quote="Sunita Joshi") == "Customer [Sunita Joshi] called."


def test_bld_c270_a_colleagues_name_stays_readable() -> None:
    people = Directory(employee_names={"asha menon": "u1"}).compile()
    found = detect.find(
        None,
        "Asha Menon called from 9876543210.",
        gatekeeper=False,
        directory=people,
        known={"Asha": ("name", "reviewer")},
    )
    assert [f.value for f in found] == ["Asha", "9876543210"]
