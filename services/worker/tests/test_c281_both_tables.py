"""BLD-C281 (L-HIDE.rules/1, DEC-103), with no database: a word in both of our name tables, a given name and a surname
(1,116 of them in all the tables since BLD-C274, 2 in the first ones), takes the capitalised word before it as a surname
and the one after it as a given name, as a word in one table does. Before, it took neither, so in lane A's demo sentence
"Customer Vaidehi Ramaswamy on … called" only "Ramaswamy" was hidden and "Vaidehi" stayed readable. A common word
("Ask", "The") is never taken along, and a role word such as "Customer" is cut off the front (BLD-C270).

Lane F's conditions (6 Dec): only the two "not in" conditions of `pii.detect._lexicon_people` change, for both of its
callers, KfinNameRecognizer's `known` (the first tables, core=True) and `_more_people` (all the tables). Made-up names and
numbers only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide import detect as hide_detect
from pii.detect import Directory, _lexicon_people, _stop_words, detect

PHONE = "9876543210"  # made up, as in test_c279_first_names


@pytest.fixture(scope="module")
def d() -> Directory:
    return Directory().compile()


def _people(text: str, d: Directory) -> list[str]:
    return [text[f.start : f.end] for f in detect(text, d, births=False) if f.type == "PERSON"]


def _hidden_names(text: str) -> list[str]:
    return [f.value for f in hide_detect.find(None, text, gatekeeper=False) if f.kind == "name"]


def _lexicon(text: str, *, core: bool) -> list[str]:
    return [text[s:e] for s, e, _ in _lexicon_people(text, _stop_words(), core=core)]


# ---- lane A's demo sentence ------------------------------------------------------------------------------------------


def test_bld_c281_the_demo_sentence_hides_the_whole_name_and_leaves_customer_readable(d: Directory) -> None:
    text = f"Customer Vaidehi Ramaswamy on {PHONE} called three times about her mandate."
    assert _hidden_names(text) == ["Vaidehi Ramaswamy"]
    assert "Vaidehi Ramaswamy" in _people(text, d)


# ---- the word before and the word after -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "name"),
    [
        (f"Vaidehi Ramaswamy called from {PHONE}.", "Vaidehi Ramaswamy"),
        (f"Ramaswamy Vaidehi called from {PHONE}.", "Ramaswamy Vaidehi"),
    ],
    ids=["last in the run, the word before", "first in the run, the word after"],
)
def test_bld_c281_a_word_in_both_tables_takes_its_capitalised_neighbours(text: str, name: str) -> None:
    assert name in _hidden_names(text)


@pytest.mark.parametrize(
    ("text", "name", "kept"),
    [
        ("Ask Ramaswamy about folio 1234567/89.", "Ramaswamy", "Ask"),
        ("Contact Prasad on folio 1234567/89.", "Prasad", "Contact"),
        ("Sent to Ramaswamy The next day, folio 1234567/89.", "Ramaswamy", "The"),
    ],
    ids=["Ask before", "Contact before", "The after"],
)
def test_bld_c281_a_common_word_is_never_taken_along(text: str, name: str, kept: str) -> None:
    assert _hidden_names(text) == [name]
    assert all(kept not in n for n in _hidden_names(text))


# ---- both callers: the first tables and all the tables ---------------------------------------------------------------


def test_bld_c281_the_first_tables_known_take_the_neighbour_of_prasad() -> None:
    """KfinNameRecognizer's `known` reads the first tables (core=True), where "prasad" and "ahmed" are in both."""
    text = f"Customer Zorawar Prasad on {PHONE} called."
    assert _lexicon(text, core=True) == ["Customer Zorawar Prasad"]
    assert _lexicon("Prasad Zorawar called.", core=True) == ["Prasad Zorawar"]


def test_bld_c281_all_the_tables_more_people_take_the_neighbour_of_ramaswamy() -> None:
    """`_more_people` reads all the tables, where "ramaswamy" is in both; the first tables don't know it."""
    text = f"Customer Vaidehi Ramaswamy on {PHONE} called."
    assert _lexicon(text, core=False) == ["Customer Vaidehi Ramaswamy"]
    assert _lexicon("Ramaswamy Vaidehi called.", core=False) == ["Ramaswamy Vaidehi"]
    assert _lexicon(text, core=True) == []


def test_bld_c281_a_word_in_one_table_reads_as_before() -> None:
    """A surname alone takes the word before it and a given name alone the word after it, as before."""
    assert _lexicon("Investor Vaidehi Sharma called.", core=True) == ["Investor Vaidehi Sharma"]
    assert _lexicon("Ask Sharma about it.", core=True) == ["Sharma"]
