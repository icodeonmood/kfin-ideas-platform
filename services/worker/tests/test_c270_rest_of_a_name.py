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


@pytest.mark.parametrize(
    ("text", "quote", "reads"),
    [
        ("Sunita Joshi, 9876543210, called.", "Joshi, 9876543210", "[Sunita Joshi], [9876543210], called."),
        (
            "Folio 1234567/89 Sunita Joshi called.",
            "1234567/89 Sunita",
            "Folio [1234567/89] [Sunita Joshi] called.",
        ),
        ("A. K. Sharma, ABCPK1234F, called.", "Sharma, ABCPK1234F", "[A. K. Sharma], [ABCPK1234F], called."),
        (
            "Mr K Sharma called from 9876543210.",
            "Sharma called from 9876543210",
            "Mr [K Sharma] [called] from [9876543210].",
        ),
        ("रवि शर्मा 8011087956", "शर्मा 8011087956", "[रवि शर्मा] [8011087956]"),
        # An address the assistant quoted with them stays hidden beside the name.
        (
            "Sunita Joshi, 12 Lake View Road, 9876543210, called.",
            "Joshi, 12 Lake View Road, 9876543210",
            "[Sunita Joshi], [12 Lake View Road], [9876543210], called.",
        ),
    ],
)
def test_bld_c270_a_name_is_hidden_whole_when_a_quote_holds_a_part_of_it_and_a_number(
    text: str, quote: str, reads: str
) -> None:
    """As in r8, where such a quote was dropped, because the number beats it. Since BLD-F119 the rest of the quote stays, and
    it pushed the name out: "Sunita" was readable."""
    assert hidden(text, quote=quote) == reads


@pytest.mark.parametrize(
    ("quote", "reads"),
    [
        ("Joshi", "Customer [Sunita]\n[Joshi] waits."),
        ("Sunita", "Customer [Sunita]\n[Joshi] waits."),
        ("Customer Sunita", "[Customer Sunita]\n[Joshi] waits."),
    ],
)
def test_bld_c270_the_rest_is_hidden_over_a_line_break_in_the_name(quote: str, reads: str) -> None:
    """The line break ends a sentence, and the part that was found is the only detail."""
    assert hidden("Customer Sunita\nJoshi waits.", quote=quote) == reads


def test_bld_c270_two_initials_are_a_part_of_the_name() -> None:
    assert hidden("A. K. Sharma called from 9876543210.", quote="Sharma") == (
        "[A. K.] [Sharma] called from [9876543210]."
    )


def test_bld_c270_lane_as_cases_hide_what_r8_hid() -> None:
    """The name model reads two names, or a name and the place before it, as one."""
    two = "Kiran Raxqzv / Sunita Joshi ABCPK9022L /."
    assert hidden(two, quote="Kiran Raxqzv") == "[Kiran Raxqzv] / [Sunita Joshi] [ABCPK9022L] /."
    assert hidden("Ravi Kumar Sharma ७९५१७८२१९५.", known="Ravi") == "[Ravi] [Kumar Sharma] [७९५१७८२१९५]."
    assert hidden("Shanti Nagar, Jaipur sunita joshi asha45@x.in.", known="Jaipur") == (
        "[Shanti Nagar], [Jaipur] [sunita joshi] [asha45@x.in]."
    )


def test_bld_c270_a_quote_that_starts_in_the_sentence_before_the_name() -> None:
    assert hidden("The form is late. Sunita Joshi waits.", quote="late. Sunita") == (
        "The form is [late. Sunita] [Joshi] waits."
    )


def test_bld_c270_a_part_carried_from_another_text_takes_the_rest_of_a_name_in_our_tables() -> None:
    """The person hid "Joshi" in an earlier message (BLD-C265). A name that is not in our tables stays as typed, because the
    rules also take a branch or a fund house for one."""
    joshi = {"Joshi": ("name", "reviewer")}
    assert hidden("Sunita Joshi waits.", carried=joshi) == "[Sunita] [Joshi] waits."
    assert hidden("Vizag branch waits.", carried={"Vizag": ("name", "reviewer")}) == "[Vizag] branch waits."


def test_bld_c270_what_is_no_name_is_not_hidden_with_the_part() -> None:
    """One or two digits, or a word people say beside a number, would be hidden all over the idea (BLD-F119)."""
    assert hidden("Mrs Sunita 89 called from 9876543210.", quote="Sunita") == (
        "Mrs [Sunita] 89 called from [9876543210]."
    )
    assert hidden("Customer Sunita Joshi called.", quote="Sunita Joshi") == "Customer [Sunita Joshi] called."
    # A lone letter is "a" everywhere, and "a/c" is an account.
    assert (
        hidden("Mr K Sharma called from 9876543210.", quote="Sharma")
        == "Mr K [Sharma] called from [9876543210]."
    )
    assert (
        hidden("The a/c 123456789012 is late.", quote="a/c 123456789012") == "The a/c [123456789012] is late."
    )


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
