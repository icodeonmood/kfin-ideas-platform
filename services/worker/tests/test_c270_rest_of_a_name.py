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
            "Mr [K Sharma] called from [9876543210].",
        ),
        ("रवि शर्मा 8011087956", "शर्मा 8011087956", "[रवि शर्मा] [8011087956]"),
        # An address the assistant quoted with them stays hidden, as a detail of its own.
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


def test_bld_c270_a_word_said_beside_a_number_is_no_part_of_the_name() -> None:
    """Only single letters are initials. The detail is the name alone, so that the idea's other texts are searched for it."""
    assert hidden("Sunita Joshi Branch Jaipur folio 1234567/89", known="Jaipur") == (
        "[Sunita Joshi] Branch [Jaipur] folio [1234567/89]"
    )
    assert hidden("Kiran Raxqzv Nominee Asha Rao 9876543210", known="Asha") == (
        "[Kiran Raxqzv] Nominee [Asha] [Rao] [9876543210]"
    )


def test_bld_c270_a_quote_that_lost_to_a_number_still_hides_the_names_in_its_sentence() -> None:
    """As in r8, where the quote stood: a PAN in mixed digits was not found by the rules then (BLD-F119)."""
    assert hidden("sunita joshi, Investor. ABCPK२४१२L", quote="Investor. ABCPK२४१२L") == (
        "[sunita joshi], Investor. [ABCPK२४१२L]"
    )


@pytest.mark.parametrize(
    ("text", "quote", "reads"),
    [
        (
            "Sunita Joshi, 12, ९८७६५०००१२",
            "Sunita Joshi, 12, ९८७६५०००१२",
            "[Sunita Joshi], [12], [९८७६५०००१२]",
        ),
        (
            "Sunita Joshi called from 9876543210.",
            "Sunita Joshi called from 9876543210",
            "[Sunita Joshi] called from [9876543210].",
        ),
        (
            "सुनीता जोशी ने 9876543210 से फोन किया।",
            "सुनीता जोशी ने 9876543210",
            "[सुनीता जोशी] ने [9876543210] से फोन किया।",
        ),
        (
            "sunita joshi, lake view road, 9876543210",
            "sunita joshi, lake view road, 9876543210",
            "[sunita joshi], [lake view road], [9876543210]",
        ),
        (
            "Sunita Joshi Raxqzv9, 9876543210",
            "Joshi Raxqzv9, 9876543210",
            "[Sunita Joshi] [Raxqzv9], [9876543210]",
        ),
    ],
)
def test_bld_c270_a_name_quoted_with_other_words_is_a_detail_of_its_own(
    text: str, quote: str, reads: str
) -> None:
    """As in r8, so that the idea's other texts are searched for the name and not for "Sunita Joshi, 12 Lake View Road".
    What was quoted beside it stays hidden, but not one everyday word: the assistant's finds are hidden in everyone's
    texts on the idea, and "called" or "ने" would be hidden there too."""
    assert hidden(text, quote=quote) == reads


@pytest.mark.parametrize(
    ("text", "quote", "reads"),
    [
        ("ABCPK८४०६L, आर. एल. राहुल", "ABCPK८४०६L, आर. एल. राहुल", "[ABCPK८४०६L], [आर. एल]. [राहुल]"),
        # "के" is "of" in Hindi too, a word BLD-F119 never hides at the end of a quote, and "एल" is then a lone letter.
        ("ABCPK८४०६L, के. एल. राहुल", "ABCPK८४०६L, के. एल. राहुल", "[ABCPK८४०६L], के. एल. [राहुल]"),
        ("Folio ७६५२३७०/२२ Mr K Rao", "७६५२३७०/२२ Mr K Rao", "Folio [७६५२३७०/२२] Mr [K Rao]"),
        (
            "8967876129 / A. K. Sharma, ABCPK१४४६L.",
            "A. K. Sharma, ABCPK१४४६L",
            "[8967876129] / [A. K. Sharma], [ABCPK१४४६L].",
        ),
        (
            "Folio ७६५२३७०/२२ / A. K. Sharma Phone Kiran Raxqzv.",
            "७६५२३७०/२२ / A. K. Sharma",
            "Folio [७६५२३७०/२२] / [A. K.] [Sharma Phone Kiran Raxqzv].",
        ),
    ],
)
def test_bld_c270_two_initials_quoted_before_a_name_are_hidden_too(text: str, quote: str, reads: str) -> None:
    """As in r8, where the rules did not know these numbers and the quote stood whole. The name model reads only "राहुल". The name
    stays a value of its own, so that the idea's other texts are searched for it."""
    assert hidden(text, quote=quote) == reads


def test_bld_c270_an_everyday_word_read_into_a_name_is_no_part_of_it() -> None:
    """The name model reads "Sunita Joshi rang" as one name. Its capital tells a surname that our tables don't know."""
    assert hidden("Sunita Joshi rang.", known="Sunita Joshi") == "[Sunita Joshi] rang."
    assert hidden("Kiran Raxqzv rang.", quote="Kiran") == "[Kiran] [Raxqzv] rang."


@pytest.mark.parametrize(
    ("text", "code", "reads"),
    [
        (
            "See https://example.org/abc?id=AK80232 for the form.",
            "AK80232",
            "See https://example.org/abc?id=[AK80232] for the form.",
        ),
        (
            "https://example.org/lookup/SZSFL438T",
            "SZSFL438T",
            "https://example.org/lookup/[SZSFL438T]",
        ),
        (
            "https://example.org/R07?ref=Kiran-Rao&x=abc",
            "Kiran-Rao",
            "https://example.org/R07?ref=[Kiran-Rao]&x=abc",
        ),
        # The name beside the address is hidden, and the address stays.
        (
            "Kiran Raxqzv https://example.org/Form?id=CG60754 waits.",
            "CG60754",
            "[Kiran Raxqzv] https://example.org/Form?id=[CG60754] waits.",
        ),
        (
            "Kiran Raxqzv www.example.org/Lookup/ZB28037 waits.",
            "ZB28037",
            "[Kiran Raxqzv] www.example.org/Lookup/[ZB28037] waits.",
        ),
        (
            "Kiran Raxqzv example.org/abc/LN07413 waits.",
            "LN07413",
            "[Kiran Raxqzv] example.org/abc/[LN07413] waits.",
        ),
    ],
)
def test_bld_c270_the_rest_of_a_web_address_is_no_name(text: str, code: str, reads: str) -> None:
    """The name model reads some addresses with a code in them as one person, with a name before them too."""
    assert hidden(text, quote=code) == reads
    assert hidden(text, known=code) == reads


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
