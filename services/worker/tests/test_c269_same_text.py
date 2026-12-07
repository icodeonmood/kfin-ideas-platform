"""BLD-C269, part 1 (L-HIDE.detect, L-HIDE.rules/1, DEC-103, non-negotiable 4; W-208, lane E's W-710): in one text, a name the
rules hide beside a detail is hidden at its other places in that text too. A name hides only in a sentence that has another
detail (rule 4), so in "Sunita Joshi called from 98…10. Sunita Joshi wants a refund." the second "Sunita Joshi" stayed
readable until the person's next save of the text, which looks for the name everywhere in it because the text hides it then
(`core.known_values`). A save now gives at once what the next save gives, and the next save gives nothing more.

No database: `find` with the assistant off, as the server runs. Made-up values only (non-negotiable 11)."""

from __future__ import annotations

import itertools
import random
import re
import time

import pytest

from hide import detect
from pii.detect import NAMES_DIR, Directory, normalise_name
from tests.test_c278_sheet_again import CASES

PHONE = "9876543210"
FOLIO = "1234567/89"
ROWS = 20_000


def _found(text: str, directory: Directory | None = None, **known: tuple[str, str]) -> list[detect.Found]:
    return detect.find(None, text, gatekeeper=False, directory=directory, known=known or None)


def _hidden(text: str, directory: Directory | None = None) -> list[tuple[str, str, int]]:
    return [(f.kind, f.value, f.start) for f in _found(text, directory)]


def _next_save(text: str, directory: Directory | None = None) -> list[tuple[str, str, int]]:
    """What the person's next save of the same words finds: what the first one hid is hidden wherever it stands, and of a
    name the rules found, the full names inside it, as `core.known_values` reads them from the rows."""
    known = {f.value: (f.kind, f.found_by) for f in _found(text, directory)}
    for value, hidden in list(known.items()):
        for name in detect.names_in(value) if hidden == ("name", "patterns") else ():
            known.setdefault(name, hidden)
    return [(f.kind, f.value, f.start) for f in _found(text, directory, **known)]


@pytest.fixture
def colleagues() -> Directory:
    names = ("Sanjay Menon", "Arjun Nair")
    return Directory(employee_names={normalise_name(n): f"user-{i}" for i, n in enumerate(names)}).compile()


def test_bld_c269_a_name_hidden_beside_a_phone_is_hidden_where_the_text_says_it_again() -> None:
    text = f"Sunita Joshi called from {PHONE}. Sunita Joshi wants a refund."
    found = _found(text)
    assert [(f.kind, f.value, f.start) for f in found] == [
        ("name", "Sunita Joshi", 0),
        ("phone", PHONE, 25),
        ("name", "Sunita Joshi", 37),
    ]
    # Found in the text itself, as the next save finds it: not a value carried from another text (BLD-C265).
    assert {(f.found_by, f.carried) for f in found} == {("patterns", False)}


def test_bld_c269_in_any_case_and_in_devanagari_as_the_next_save_finds_it() -> None:
    assert _hidden(f"Sunita Joshi called from {PHONE}. SUNITA JOSHI wants a refund.") == [
        ("name", "Sunita Joshi", 0),
        ("phone", PHONE, 25),
        ("name", "SUNITA JOSHI", 37),
    ]
    assert _hidden(f"Asha Verma called from {PHONE}. We had asha verma on the list.") == [
        ("name", "Asha Verma", 0),
        ("phone", PHONE, 23),
        ("name", "asha verma", 42),
    ]
    assert _hidden(f"सुनीता जोशी ने {PHONE} से फोन किया। सुनीता जोशी को रिफंड चाहिए।") == [
        ("name", "सुनीता जोशी", 0),
        ("phone", PHONE, 15),
        ("name", "सुनीता जोशी", 39),
    ]


def test_bld_c269_the_full_name_inside_a_longer_one_is_hidden_where_it_is_said_alone() -> None:
    """The name model reads "Jaipur Sunita Joshi" as one name; the text says "Sunita Joshi" again (BLD-C272, `names_in`)."""
    text = f"Jaipur Sunita Joshi {PHONE} called. We told Sunita Joshi to wait."
    assert _hidden(text) == [
        ("name", "Jaipur Sunita Joshi", 0),
        ("phone", PHONE, 20),
        ("name", "Sunita Joshi", 47),
    ]


def test_bld_c269_a_name_beside_the_one_said_again_is_hidden_as_the_next_save_hides_it() -> None:
    """The name said again is a hidden detail in its own sentence, so a customer beside it is hidden there (rule 4), and where
    that one is said again too, as saving the text again and again would hide them."""
    text = f"Sunita Joshi called from {PHONE}. Sunita Joshi met Ravi Sharma. Ravi Sharma rang twice."
    assert _hidden(text) == [
        ("name", "Sunita Joshi", 0),
        ("phone", PHONE, 25),
        ("name", "Sunita Joshi", 37),
        ("name", "Ravi Sharma", 54),
        ("name", "Ravi Sharma", 67),
    ]


TEXTS = [
    f"Sunita Joshi called from {PHONE}. Sunita Joshi wants a refund.",
    f"Sunita Joshi called from {PHONE}. SUNITA JOSHI wants a refund.",
    f"Jaipur Sunita Joshi {PHONE} called. We told Sunita Joshi to wait.",
    f"Sunita Joshi called from {PHONE}. Sunita Joshi met Ravi Sharma. Ravi Sharma rang twice.",
    f"Folio {FOLIO} belongs to Meena Iyer.\nMeena Iyer asked twice.\nMeena Iyer is waiting.",
    f"सुनीता जोशी ने {PHONE} से फोन किया। सुनीता जोशी को रिफंड चाहिए।",
    f"Asha called from {PHONE}. Asha wants a refund.",
]


@pytest.mark.parametrize("text", TEXTS)
def test_bld_c269_a_save_hides_at_once_what_the_next_save_of_the_same_words_hides(text: str) -> None:
    assert _hidden(text) == _next_save(text)


def test_bld_c269_half_a_name_said_alone_stays_as_before() -> None:
    """Only the value and the full names in it are looked for, never a first name alone (BLD-C265's known limits)."""
    text = f"Sunita Joshi called from {PHONE}. Sunita wants a refund."
    assert _hidden(text) == [("name", "Sunita Joshi", 0), ("phone", PHONE, 25)]


def test_bld_c269_a_colleague_beside_the_name_said_again_stays_readable(colleagues: Directory) -> None:
    text = f"Sunita Joshi called from {PHONE}. Sunita Joshi and Sanjay Menon want a refund."
    values = [value for _, value, _ in _hidden(text, colleagues)]
    assert not any("Sanjay" in v or "Menon" in v for v in values)


def test_bld_c269_a_clients_name_that_holds_the_customers_stays_the_clients() -> None:
    """The client "Aditya Birla Sun Life" and a customer named "Aditya Birla" (BLD-C276): the name said again is hidden, the
    client's name is read as the name model reads it."""
    clients = Directory(
        clients={"Aditya Birla Sun Life": "CLIENT_AMC"}, never_person={"aditya birla sun life"}
    ).compile()
    text = f"Aditya Birla Sun Life folio {FOLIO} for Aditya Birla. Aditya Birla called again."
    assert _hidden(text, clients) == [
        ("folio", FOLIO, 28),
        ("name", "Aditya Birla", 43),
        ("name", "Aditya Birla", 57),
    ]


def test_bld_c269_a_name_hidden_without_a_detail_beside_it_is_not_looked_for() -> None:
    """Nothing hides with no detail in the text: the rule starts only from a name hidden beside one."""
    assert _hidden("Sunita Joshi called. Sunita Joshi wants a refund.") == []


# ---- a long sheet: each name is looked for where its first word stands (`detect._Words`) ---------------------------


@pytest.mark.parametrize(("text", "value"), CASES)
def test_bld_c269_a_name_is_found_where_value_places_finds_it(text: str, value: str) -> None:
    assert detect._Words(text).places(value) == detect.value_places(text, value)


def test_bld_c269_a_name_is_found_where_value_places_finds_it_in_made_up_texts() -> None:
    rnd = random.Random(269)
    words = [
        "Rao",
        "rao",
        "RAO",
        "x",
        "X",
        "किरण",
        "किरणों",
        "ों",
        "Kiran",
        "9876543210",
        "९८७६",
        "Name ••••ao",
        "a_b",
    ]
    words += ["İsha", "ısha", "Isha", "isha", "D'Souza", "d’souza", "Straße", "STRASSE", "Rao9", "ß"]
    gaps = [" ", "  ", "\n", "\t", "-", ", ", "", "'", "’", "'s ", ". "]
    for _ in range(4000):
        text = "".join(rnd.choice(words) + rnd.choice(gaps) for _ in range(rnd.randint(1, 14)))
        value = " ".join(rnd.choice(words) for _ in range(rnd.randint(1, 3)))
        assert detect._Words(text).places(value) == detect.value_places(text, value), (text, value)


def test_bld_c269_the_names_beside_the_places_are_those_names_near_gives() -> None:
    """`_Near`, which reads each sentence once, against `names_near` in made-up texts: titles and initials before a name,
    sentence ends of every kind, and places that run into a name or across a sentence end."""
    rnd = random.Random(2690)
    words = [
        "Sunita",
        "Joshi",
        "Dr.",
        "Mr",
        "A.",
        "K.",
        "called",
        "folio",
        "x",
        "।",
        "Ravi",
        "Verma",
        "?",
        "wait",
    ]
    gaps = [" ", "  ", ". ", "\n", "! ", ", ", "। "]
    for _ in range(3000):
        text = "".join(rnd.choice(words) + rnd.choice(gaps) for _ in range(rnd.randint(1, 16)))
        spans = [m.span() for m in re.finditer(r"\S+(?: \S+)?", text) if rnd.random() < 0.4]
        places = []
        for _ in range(rnd.randint(1, 4)):
            a = rnd.randrange(len(text))
            b = min(len(text), a + rnd.randint(1, 20))
            places.append(detect.Found(a, b, "name", text[a:b], "patterns"))
        want = {(f.start, f.end) for f in detect.names_near(text, spans, places)}
        assert {(f.start, f.end) for f in detect._Near(text, spans).beside(places)} == want, (
            text,
            spans,
            places,
        )


def test_bld_c269_a_sheet_of_20000_customers_each_said_twice_is_read_in_a_few_seconds() -> None:
    """Each row has a phone, and a second list says every name again with none: each name was looked for in the whole
    sheet, which took more than three minutes here. Made-up names from our tables."""
    rnd = random.Random(20000)

    def table(name: str) -> list[str]:
        return (NAMES_DIR / name).read_text(encoding="utf-8").split()

    given = table("given.txt") + table("given_more.txt")
    surnames = table("surnames.txt") + table("surnames_more.txt")
    names = [f"{rnd.choice(given).title()} {rnd.choice(surnames).title()}" for _ in range(ROWS)]
    rows = [f"{name}\t{9876500000 + i}\n" for i, name in enumerate(names)] + [
        f"{name}\tpaid\n" for name in names
    ]
    text = "".join(rows)
    starts = [0]
    for row in rows[:-1]:
        starts.append(starts[-1] + len(row))
    spans = [(at, at + len(row.split("\t")[0])) for at, row in zip(starts, rows, strict=True)]
    phones = detect.pattern_finds(text)
    near = detect._outside(text, detect.names_near(text, spans, phones), phones)
    chosen = detect.non_overlapping([*phones, *near])
    assert len(chosen) == 2 * ROWS
    started = time.monotonic()
    out = detect._said_again(text, chosen, lambda: spans)
    assert time.monotonic() - started < 8
    assert len(out) == 3 * ROWS
    assert [f.value for f in out if f.start >= starts[ROWS]] == names


def test_bld_c269_a_chain_of_3000_rows_each_naming_the_one_before_is_read_in_a_few_seconds() -> None:
    """Lane A's shape: the first row has a phone, and each row names a new customer beside the one before, so each round
    finds one more name. Each round read every name of the text again: 3,000 rows took two minutes here."""
    rnd = random.Random(3000)

    def table(name: str) -> list[str]:
        return (NAMES_DIR / name).read_text(encoding="utf-8").split()

    given, surnames = table("given.txt"), table("surnames.txt")
    pool = (f"{rnd.choice(given).title()} {rnd.choice(surnames).title()}" for _ in range(10 * ROWS))
    names = list(dict.fromkeys(pool))[:3000]
    rows, spans, at = [f"{names[0]} {PHONE}\n"], [(0, len(names[0]))], 0
    for before, name in itertools.pairwise(names):
        at += len(rows[-1])
        rows.append(f"{name} met {before}\n")
        spans += [(at, at + len(name)), (at + len(name) + 5, at + len(name) + 5 + len(before))]
    text = "".join(rows)
    phone = detect.pattern_finds(text)
    chosen = detect.non_overlapping([*phone, *detect.names_near(text, spans[:1], phone)])
    started = time.monotonic()
    out = detect._said_again(text, chosen, lambda: spans)
    assert time.monotonic() - started < 8
    assert [(f.start, f.end) for f in out if f.kind == "name"] == spans
