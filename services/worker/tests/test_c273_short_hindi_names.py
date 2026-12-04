"""BLD-C273 (lane B's find on BLD-C270): a Hindi name of two characters is hidden beside the part of the name that was found,
and the small words round a name ("ने", "को") never are. The name model is the real one."""

from __future__ import annotations

import pytest

from hide import detect
from pii.detect import Directory, _deva_lexicon, _deva_stop
from tests.test_c270_rest_of_a_name import hidden

PEOPLE = Directory().compile()


@pytest.mark.parametrize(
    ("name", "part", "rest"),
    [
        ("सुनीता झा", "सुनीता", "झा"),
        ("रवि भट", "रवि", "भट"),
        # Not in our tables. The rules read the word before a surname as the given name.
        ("जय जोशी", "जोशी", "जय"),
        ("यश शर्मा", "शर्मा", "यश"),
        ("ओम शर्मा", "शर्मा", "ओम"),
    ],
)
def test_bld_c273_a_name_of_two_characters_is_hidden_with_the_part_that_was_found(
    name: str, part: str, rest: str
) -> None:
    text = f"{name} ने 9876543210 से फोन किया।"
    reads = f"{name.replace(part, f'[{part}]').replace(rest, f'[{rest}]')} ने [9876543210] से फोन किया।"
    assert hidden(text, quote=part) == reads
    assert hidden(text, known=part) == reads
    assert hidden(text) == f"[{name}] ने [9876543210] से फोन किया।"


def test_bld_c273_the_small_words_round_a_name_are_never_a_value() -> None:
    """Every word of the table that ends a name in Hindi, but "कुमारी", beside a name in our tables and with the assistant
    quoting any of it. What it finds is hidden in everyone's texts on the idea, and "ने" would be hidden there."""
    given, surnames = _deva_lexicon()
    words = sorted(_deva_stop() - given - surnames - {"कुमारी"})
    assert {"ने", "को", "से", "का", "की", "के"} <= set(words)
    for w in words:
        for text in (f"सुनीता जोशी {w} 9876543210", f"{w} सुनीता झा 9876543210", f"जय {w} जोशी 9876543210"):
            first, *_, last = text.split()
            for quote in (first, text.split()[1], text.split()[2], f"{first} {text.split()[1]}", text):
                if quote == w:
                    continue  # the assistant's own find
                found = detect.find(
                    None, text, gatekeeper=False, directory=PEOPLE,
                    gate=[detect.Found(text.index(quote), text.index(quote) + len(quote), "name", quote, "gatekeeper")],
                )  # fmt: skip
                assert w not in [f.value for f in found], (text, quote)
                assert last in [f.value for f in found]


def test_bld_c273_one_short_word_quoted_beside_a_name_is_no_value() -> None:
    """Only the rest of a name the rules read counts: "दो" (two) would be hidden all over the idea."""
    text = "सुनीता जोशी दो 9876543210"
    assert hidden(text, quote=text) == "[सुनीता जोशी] दो [9876543210]"


@pytest.mark.parametrize(
    "text", ["जोशी को बताया, 9876543210", "जोशी से पूछा, 9876543210", "जय हिंद, जोशी ने 9876543210 दिया"]
)
def test_bld_c273_a_short_word_that_is_no_part_of_the_name_stays_readable(text: str) -> None:
    """Lane B's cases: "जय" is also "victory", and is only a name directly before a surname."""
    reads = text.replace("जोशी", "[जोशी]").replace("9876543210", "[9876543210]")
    assert hidden(text, quote="जोशी") == reads
    assert hidden(text, known="जोशी") == reads


@pytest.mark.parametrize("name", ["सुनीता कुमारी", "मीना कुमारी"])
def test_bld_c273_kumari_is_a_last_name_too(name: str) -> None:
    """It ends a name as "Miss" (कुमारी वसुधा), and stands last in many. Quoted with the number, it is hidden (lane B)."""
    first, last = name.split()
    text = f"{name}, 9876543210 से फोन किया।"
    assert hidden(text, quote=f"{name}, 9876543210") == f"[{first}] [{last}], [9876543210] से फोन किया।"


@pytest.mark.parametrize("day", ["आज", "कल"])
def test_bld_c273_today_and_yesterday_before_a_last_name_are_no_first_name(day: str) -> None:
    """ "आज जोशी जी ने 98…10 से फोन किया" is how a call note starts (lane B)."""
    text = f"{day} जोशी ने 9876543210 से फोन किया।"
    reads = f"{day} [जोशी] ने [9876543210] से फोन किया।"
    assert hidden(text) == hidden(text, quote="जोशी") == hidden(text, known="जोशी") == reads
