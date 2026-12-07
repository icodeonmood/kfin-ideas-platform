"""BLD-C281 (L-HIDE.rules/1, DEC-103), with no database: a word in both of our name tables, a given name and a surname
(1,116 of them in all the tables since BLD-C274, 2 in the first ones), takes the capitalised word before it as a surname
and the one after it as a given name, as a word in one table does. Before, it took neither, so in lane A's demo sentence
"Customer Vaidehi Ramaswamy on … called" only "Ramaswamy" was hidden and "Vaidehi" stayed readable. A common word
("Ask", "The") is never taken along, and a role word such as "Customer" is cut off the front (BLD-C270).

Lane F's conditions (6 Dec): only the two "not in" conditions of `pii.detect._lexicon_people` change. Of its two callers,
`_more_people` (all the tables) takes the neighbours, and KfinNameRecognizer's `known` (the first tables, core=True) reads
as in r9 (lane A's counts, lane E's W-676). Made-up names and numbers only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide import detect as hide_detect
from pii.detect import Directory, _lexicon_people, _stop_words, detect, normalise_name

PHONE = "9876543210"  # made up, as in test_c279_first_names
FOLIO = "1234567/89"  # made up, as in test_c274_more_names
PAN = "ABCPK1234F"  # made up, as in test_c274_more_names
COLLEAGUES = (
    "Sanjay Menon",
    "Arjun Nair",
    "Kavitha Rao",
)  # made up, as in lane A's measure 4 (run 47783920164)


@pytest.fixture(scope="module")
def d() -> Directory:
    return Directory().compile()


@pytest.fixture(scope="module")
def colleagues() -> Directory:
    return Directory(
        employee_names={normalise_name(n): f"user-{i}" for i, n in enumerate(COLLEAGUES)}
    ).compile()


def _people(text: str, d: Directory) -> list[str]:
    return [text[f.start : f.end] for f in detect(text, d, births=False) if f.type == "PERSON"]


def _hidden_names(text: str, directory: Directory | None = None) -> list[str]:
    found = hide_detect.find(None, text, gatekeeper=False, directory=directory)
    return [f.value for f in found if f.kind == "name"]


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


@pytest.mark.parametrize("core", [True, False], ids=["the first tables", "all the tables"])
@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Ask Prasad about it.", "Prasad"),
        ("Contact Ahmed today.", "Ahmed"),
        ("Sent to Prasad The next day.", "Prasad"),
    ],
    ids=["Ask before", "Contact before", "The after"],
)
def test_bld_c281_a_common_word_is_never_taken_along_by_either_caller(
    text: str, name: str, core: bool
) -> None:
    assert _lexicon(text, core=core) == [name]


# ---- the two callers: all the tables change, the first tables read as in r9 (lane E, W-676) -------------------------


def test_bld_c281_the_first_tables_read_as_in_r9_and_all_the_tables_take_the_neighbour_of_prasad(
    d: Directory,
) -> None:
    """KfinNameRecognizer's `known` reads the first tables (core=True), where only "prasad" and "ahmed" are in both. It
    reads as in r9: lane A's counts (run 47782901151) found that it hid no name that `_more_people` leaves, only 1,053
    more ordinary words beside those two. `_more_people` reads all the tables and takes the neighbours, so the name is
    still hidden whole."""
    text = f"Customer Zorawar Prasad on {PHONE} called."
    assert _lexicon(text, core=True) == ["Prasad"]
    assert _lexicon("Prasad Zorawar called.", core=True) == ["Prasad"]
    assert _lexicon("Customer Mahika Ahmed called.", core=True) == ["Ahmed"]
    assert _lexicon("Ahmed Mahika called.", core=True) == ["Ahmed"]
    assert _lexicon(text, core=False) == ["Customer Zorawar Prasad"]
    assert _lexicon("Prasad Zorawar called.", core=False) == ["Prasad Zorawar"]
    assert _lexicon("Customer Mahika Ahmed called.", core=False) == ["Customer Mahika Ahmed"]
    assert _lexicon("Ahmed Mahika called.", core=False) == ["Ahmed Mahika"]
    assert _hidden_names(text) == ["Zorawar Prasad"]
    assert "Zorawar Prasad" in _people(text, d)
    assert _hidden_names(f"Prasad Zorawar called from {PHONE}.") == ["Prasad Zorawar"]
    assert _hidden_names(f"Customer Zorawar Prasad folio {FOLIO} is late.") == ["Zorawar Prasad"]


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


# ---- what r9 already read right stays so (lane A's measures 3 and 4) ----------------------------------------------


@pytest.mark.parametrize(
    ("text", "names"),
    [
        (f"Nominee Prasad Dhawan PAN {PAN} is wrong.", ["Prasad Dhawan PAN"]),
        (f"Ahmed Sekhose Anna Nagar Branch, folio {FOLIO}.", ["Ahmed Sekhose", "Anna Nagar Branch"]),
        (f"Customer says Madam Satheesh Ahmed {PHONE} twice.", ["Madam", "Satheesh Ahmed"]),
    ],
    ids=["PAN", "Branch", "Madam"],
)
def test_bld_c281_a_label_beside_prasad_or_ahmed_is_hidden_as_in_r9(text: str, names: list[str]) -> None:
    """Lane A's measure 3 (run 47782901151): with the first tables changed, these labels moved in or out of the name
    ("PAN" came out, "Branch" came out, "Madam" came out). With `known` as in r9 they read as r9 reads them. Whether a
    place or a label belongs in a name at all is P11, parked for the lead."""
    assert _hidden_names(text) == names


@pytest.mark.parametrize(
    ("text", "names"),
    [
        (f"Customer Mahika Ahmed Sanjay Menon folio {FOLIO} is late.", ["Mahika Ahmed"]),
        (f"Customer Rudransh Ahmed Kavitha Rao folio {FOLIO} is late.", ["Rudransh Ahmed"]),
        (f"Please ask Arjun Nair about Aarohi Ayyanar, folio {FOLIO}.", ["Aarohi Ayyanar"]),
    ],
    ids=["Ahmed, then a colleague", "Ahmed, then another colleague", "a colleague, then the customer"],
)
def test_bld_c281_a_customers_name_beside_a_colleagues_is_hidden_as_well_as_in_r9_or_better(
    text: str, names: list[str], colleagues: Directory
) -> None:
    """Lane A's measure 4 (run 47783920164): with the first tables changed, "Ahmed" reached into the colleague's name
    after it, and the whole run was left as a colleague's, so "Mahika Ahmed", which r9 hides, showed. A-more makes no
    such text worse than r9, and "Aarohi Ayyanar" is now hidden whole where r9 hid "Ayyanar" alone. The colleague's
    name is never hidden."""
    assert _hidden_names(text, colleagues) == names
