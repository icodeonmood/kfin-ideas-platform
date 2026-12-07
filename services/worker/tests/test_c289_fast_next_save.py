"""BLD-C289 (L-HIDE.detect, L-HIDE.rules/1, DEC-103, non-negotiable 4; lane E's W-740, W-743): a text's next save looks
for every value the idea hides wherever it stands (`known_finds`), and a long sheet saved again took minutes. Each value
was searched for over the whole text: on this Mac a sheet of 5,000 rows, a name and a phone in each, took 16 s, the
phones 12 s of it, and 20,000 rows about 255 s. Now the text is read once (`_Words`), and each value is looked for only
where it can start: a word where its first word stands, a long number where its digits stand with the gaps taken out.

The places are the same as before: `value_places`, which searched the whole text, is what each is checked against here,
on made-up texts that hold names in two scripts, numbers written with and without gaps, in Devanagari digits, inside
longer numbers and in groups of four, masks, and values with a word or a digit beside them. Made-up values only
(non-negotiable 11)."""

from __future__ import annotations

import random
import time

import pytest

from hide import detect
from hide.detect import Found, _Words, known_finds, value_places
from pii.detect import _deva_lexicon, _lexicon

PIECES = [
    "Asha Verma", "asha  verma", "ASHA VERMA", "Asha Vermani", "Ravi Kumar Sharma", "Kumar Sharma", "रवि कुमार",
    "किरण", "किरणों", "9876543210", "98765 43210", "98765-43210", "+91 98765 43210", "+919876543210",
    "९८७६५४३२१०", "1234 9876 5432 10", "1234 5678 9012 3456", "7654321/12", "765 4321/12", "19876543210",
    "98765432101", "ABCPK1234L", "abcpk1234l", "asha85@example.com", "asha.verma85@example.com", "upi9876@ybl",
    "Name ••••ma", "Phone ••••10", "Folio ••••12", "Sunita Joshi", "Jaipur Sunita Joshi", "joshi",
]  # fmt: skip
GAPS = [" ", "  ", "\t", "\n", ", ", ". ", "-", "", "/", " (", ") ", "x", "no", " ₹", " "]
VALUES = sorted(
    {*PIECES, "Verma", "98765", "43210 98765", "1234 5678", "9012 3456", "Joshi Asha", "+91 9876543210"}
)


def _text(rnd: random.Random) -> str:
    return "".join(rnd.choice(PIECES) + rnd.choice(GAPS) for _ in range(rnd.randint(1, 14)))


@pytest.mark.parametrize("seed", range(40))
def test_bld_c289_each_value_is_found_where_a_search_of_the_whole_text_finds_it(seed: int) -> None:
    """Guard, the same before and after: every value, a name, a number or any other, in texts of every shape."""
    rnd = random.Random(seed)
    for _ in range(25):
        text = _text(rnd)
        words = _Words(text)
        for value in VALUES:
            assert words.places(value) == value_places(text, value), (seed, text, value)


@pytest.mark.parametrize("seed", range(10))
def test_bld_c289_the_next_save_finds_the_same_places_as_before(seed: int) -> None:
    """Guard, the same before and after: `known_finds` gives each value's places, in the order of `known`, as a search of
    the whole text for each gave them."""
    rnd = random.Random(1000 + seed)
    for _ in range(25):
        text = _text(rnd)
        known = {
            v: ("phone" if any(ch.isdigit() for ch in v) else "name", "patterns")
            for v in rnd.sample(VALUES, 12)
        }
        expected = [
            Found(s, e, kind, text[s:e], by)
            for v, (kind, by) in known.items()
            for s, e in value_places(text, v)
        ]
        assert known_finds(text, known) == expected, (seed, text)


def _sheet(rows: int) -> tuple[str, dict[str, tuple[str, str]]]:
    """A sheet of customers, a name and a phone in each row, and what its first save hid: every name and every phone."""
    given, surnames = (sorted(words) for words in _lexicon())
    rnd = random.Random(289)
    names = [f"{rnd.choice(given).title()} {rnd.choice(surnames).title()}" for _ in range(rows)]
    phones = [f"98765{i:05d}" for i in range(rows)]
    text = "".join(f"{n}\t{p}\n" for n, p in zip(names, phones, strict=True))
    known = {n: ("name", "patterns") for n in names} | {p: ("phone", "patterns") for p in phones}
    return text, known


def test_bld_c289_a_long_sheet_saved_again_reads_its_hidden_values_in_seconds() -> None:
    """4,000 rows: about 10 s before on this Mac, each value searched for over the whole text. The bound is loose for CI."""
    text, known = _sheet(4000)
    started = time.monotonic()
    found = known_finds(text, known)
    took = time.monotonic() - started
    assert len(found) >= 8000
    assert {f.kind for f in found} == {"name", "phone"}
    assert took < 3.0, f"{took:.1f} s"


def test_bld_c289_a_value_of_no_word_and_no_number_is_still_found() -> None:
    """Guard: one that starts with no word ("₹500 cash", "(Asha)") is searched for as before."""
    text = "Paid ₹500 cash to (Asha) and ₹500 cash again."
    for value in ("₹500 cash", "(Asha)"):
        assert _Words(text).places(value) == value_places(text, value) != []
    assert detect.known_finds(text, {"(Asha)": ("name", "patterns")}) == [
        Found(18, 24, "name", "(Asha)", "patterns")
    ]


def test_bld_c289_a_place_that_starts_inside_one_a_mask_leaves_out_is_not_taken() -> None:
    """`value_places` goes on from the end of each place it finds, also one inside a mask, which it then leaves out. Part 1's
    `_Words` went on from its start, and took "ma ma" at 12 here (fc9837fc, checked against its own module)."""
    text = "Name ••••ma ma ma"
    assert value_places(text, "ma ma") == []
    assert _Words(text).places("ma ma") == []


DEVANAGARI_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")


def test_bld_c289_a_sheet_in_devanagari_saved_again_reads_its_hidden_values_in_seconds() -> None:
    """Its names in Devanagari and its phones in Devanagari digits: the text is read as typed and with its digits as 0-9
    (`fold_digits`), each once, not once for every value. The bound is loose for CI."""
    given, surnames = (sorted(words) for words in _deva_lexicon())
    rnd = random.Random(2890)
    names = [f"{rnd.choice(given)} {rnd.choice(surnames)}" for _ in range(3000)]
    phones = [f"98765{i:05d}".translate(DEVANAGARI_DIGITS) for i in range(3000)]
    text = "".join(f"{n}\t{p}\n" for n, p in zip(names, phones, strict=True))
    known = {n: ("name", "patterns") for n in names} | {p: ("phone", "patterns") for p in phones}
    started = time.monotonic()
    found = known_finds(text, known)
    took = time.monotonic() - started
    assert {f.kind for f in found} == {"name", "phone"} and len(found) >= 6000
    assert took < 3.0, f"{took:.1f} s"


def test_bld_c289_a_short_text_on_an_idea_that_hides_a_whole_sheet_is_read_at_once() -> None:
    """Guard, the same before and after: 40,000 values hidden on the idea, and a text of three sentences. Only the values
    that can start in it are matched, and no pattern is built for the others."""
    text, known = _sheet(20000)
    rows = text.splitlines()
    name, phone = rows[7].split("\t")
    short = (
        f"{name} called again from {phone} about the refund. {rows[9].split(chr(9))[0]} wants the statement."
    )
    started = time.monotonic()
    found = known_finds(short, known)
    took = time.monotonic() - started
    assert [f.value for f in found][:1] == [name] and phone in [f.value for f in found]
    assert took < 1.0, f"{took:.2f} s"
