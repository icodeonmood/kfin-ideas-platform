"""BLD-C274: the name tables know southern, eastern, north-eastern, western, Punjabi, Muslim, Christian and Parsi names, and no
name that was hidden whole before shows a part since (L-HIDE.detect, non-negotiable 4). The names are lane G's."""

from __future__ import annotations

import random
import re
from pathlib import Path

import pytest

from hide import detect
from pii import detect as tagger
from pii.detect import Directory, normalise_name

NOBODY = Directory().compile()
TEXTS = [
    "{} 9876543210 asked why the SIP failed.",
    "Folio 1234567/89 belongs to {}.",
    "Mail from {}, asha40@gmail.com, came today.",
    "nominee {} PAN ABCPK1234L",
]
# The kind of the new word (given, surname, both), where the unknown word stands (before, after), and the name. The unknown
# word is made up from syllables, so no table will ever hold it. Each of the 960 texts was hidden whole before the new names.
THREE = [
    line.split("\t")
    for line in (Path(__file__).parent / "fixtures" / "c274_three_words.tsv").read_text("utf-8").splitlines()
]


def shown(names: list[str]) -> list[str]:
    """The texts in which a letter of the name stays readable for others."""
    out = []
    for name in names:
        for text in TEXTS:
            full = text.format(name)
            at = full.index(name)
            hidden = {
                i
                for f in detect.find(None, full, gatekeeper=False, directory=NOBODY)
                for i in range(f.start, f.end)
            }
            if any(ch.isalpha() and at + i not in hidden for i, ch in enumerate(name)):
                out.append(full)
    return out


@pytest.mark.parametrize("kind", ["given", "surname", "both"])
@pytest.mark.parametrize("unknown", ["before", "after"])
def test_bld_c274_a_name_that_was_hidden_whole_stays_whole(kind: str, unknown: str) -> None:
    """A run of capitalised words is read from its first and last known word. "Xyz Mehtab Dhillon" was whole because Dhillon
    takes both words before it; with Mehtab known too, "Xyz" would show."""
    names = [name for k, where, name in THREE if (k, where) == (kind, unknown)]
    assert len(names) == 40
    assert shown(names) == []


@pytest.mark.parametrize(
    "name",
    [
        "Murugan Selvam", "Karuppaiah Dhanasekar", "Sreelatha Thekkeveettil", "Venkaiah Nallamothu", "Lingegowda Holla",
        "Dipali Karmakar", "Brundaban Dalabehera", "Zodinpuii Chhuanawma", "Keneilhou Leishangthem", "Baljeet Dhillon",
        "Nirav Bhojwani", "Shriniwas Deodhar", "Badruddin Naqvi", "Benedict Noronha", "Pirojsha Cawasji",
    ],
)  # fmt: skip
def test_bld_c274_a_name_from_each_region_is_hidden_whole_in_either_case(name: str) -> None:
    assert shown([name, name.lower()]) == []


@pytest.mark.parametrize(
    "name", ["Dipali Vabbureni", "Vabbureni Karmakar", "Badruddin Vabbureni", "Vabbureni Naqvi"]
)
def test_bld_c274_a_new_name_takes_the_unknown_word_beside_it_as_todays_do(name: str) -> None:
    assert shown([name]) == []


def test_bld_c274_one_new_name_in_lower_case_is_no_name() -> None:
    """Two known names side by side are one in any case; a single word is not, as before (BLD-C251)."""
    text = "dipali ne bola folio 1234567/89 late hai"
    assert [f.value for f in detect.find(None, text, gatekeeper=False, directory=NOBODY)] == ["1234567/89"]


@pytest.mark.parametrize("name", ["given", "surnames"])
def test_bld_c274_the_new_tables_hold_single_lower_case_words_that_the_first_do_not(name: str) -> None:
    words = (tagger.NAMES_DIR / f"{name}_more.txt").read_text("utf-8").splitlines()
    first = (tagger.NAMES_DIR / f"{name}.txt").read_text("utf-8").split()
    assert words == sorted(set(words)) and not set(words) & set(first)
    assert all(re.fullmatch(r"[a-z]{3,}|[a-z]'[a-z]{2,}", w) for w in words)
    everyday = tagger._ordinary()[1] | {
        "branch",
        "redemption",
        "statement",
        "sathe",
        "waris",
        "varsha",
        "kadu",
    }
    assert not everyday & set(words)


# ---- what today's tables and the name model find is never given up for a new name's sake ---------------------------


def hidden_in(text: str) -> list[str]:
    return [f.value for f in detect.find(None, text, gatekeeper=False, directory=NOBODY)]


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("R. Abhilash Customer 9876543210 again.", "R. Abhilash"),
        ("A. K. Vandana Edward Yesterday 9876543210 again.", "A. K. Vandana Edward"),
        ("folio 1234567/89 of S. Chandrakala Yesterday.", "S. Chandrakala"),
    ],
)
def test_bld_c274_the_initials_before_a_new_name_stay_hidden_with_it(text: str, name: str) -> None:
    """The name model reads "R. Abhilash". The tables read "Abhilash Customer", which is longer, and "R." by itself is no detail."""
    assert name in hidden_in(text)


@pytest.mark.parametrize("between", ["\n", " "])
def test_bld_c274_a_customer_beside_a_colleague_is_still_tagged(between: str) -> None:
    """Four capitalised words in a row are one find of the tables, and a find with a colleague in it is dropped whole. It must
    not take the customer's own find with it."""
    customer, colleague = "Akram Bijaya", "Venkataramana Verghese"
    d = Directory(employee_names={normalise_name(colleague): "E1"}).compile()
    found = tagger.detect(f"{customer}{between}{colleague}\n9876543210", d)
    assert [(f.type, f.value) for f in found][:2] == [("PERSON", customer), ("KFIN_EMPLOYEE", colleague)]


def test_bld_c274_every_letter_that_was_hidden_or_tagged_still_is(monkeypatch: pytest.MonkeyPatch) -> None:
    """Made-up texts with names of all the tables and unknown words in every mix, read as before BLD-C274 and then
    with it."""
    rnd = random.Random(274)
    tables = [sorted(t) for t in (*tagger._first_lexicon(), *tagger._lexicon())]
    unknown = ["vabbureni", "jamburika", "lakkemadu", "tinkolesh"]
    colleagues = [f"{rnd.choice(tables[2])} {rnd.choice(tables[3])}".title() for _ in range(20)]
    d = Directory(
        employee_names={normalise_name(c): f"E{i}" for i, c in enumerate(colleagues)},
        clients={"Sundaram": "CLIENT_AMC", "Bajaj Finserv": "CLIENT_AMC"},
        never_person={"sundaram", "bajaj finserv"},
    ).compile()

    def name() -> str:
        words = [rnd.choice(rnd.choice([*tables, unknown])) for _ in range(rnd.choice([1, 2, 2, 3, 3, 4]))]
        said = " ".join(words) if rnd.random() < 0.2 else " ".join(words).title()
        before = rnd.choice(["", "", "", "R. ", "A. K. ", "Mrs. ", "Branch "])
        return before + said + rnd.choice(["", "", "", " Statement", " Sundaram", "'s"])

    texts = []
    for _ in range(400):
        people = [name(), rnd.choice([name(), rnd.choice(colleagues)])]
        rnd.shuffle(people)
        detail = rnd.choice(["9876543210", "folio 1234567/89", "asha40@gmail.com"])
        texts.append(
            rnd.choice([" ", "\n", ", ", " and "]).join([*people, detail]) + rnd.choice([".", " again."])
        )

    def letters(text: str, found: list[detect.Found] | list[tagger.Found]) -> set[int]:
        return {i for f in found for i in range(f.start, f.end) if text[i].isalnum()}

    def read(text: str) -> tuple[set[int], set[int]]:
        hidden = detect.find(None, text, gatekeeper=False, directory=d)
        return letters(text, hidden), letters(text, tagger.detect(text, d))

    now = [read(t) for t in texts]
    monkeypatch.setattr(tagger, "_lexicon", tagger._first_lexicon)
    monkeypatch.setattr(tagger, "_more_people", lambda *_a: [])
    before = [read(t) for t in texts]
    lost = [t for t, a, b in zip(texts, before, now, strict=True) if a[0] - b[0] or a[1] - b[1]]
    assert lost == []
    assert sum(b[0] > a[0] for a, b in zip(before, now, strict=True)) > 50  # and the new tables do find more


def test_bld_c274_the_full_name_inside_a_longer_one_is_looked_for_as_before() -> None:
    """BLD-C272 looks for the names inside "Jaipur Sunita Ravi Joshi" in the idea's other texts. With a new name in front, the
    tables read all four words as one name."""
    assert "Sunita Ravi Joshi" in detect.names_in("Jaipur Sunita Ravi Joshi")
    assert "Sunita Ravi Joshi" in detect.names_in("Murugan Sunita Ravi Joshi")


def test_bld_c274_the_tables_are_read_from_disk_once() -> None:
    """A sheet has thousands of names, and each one is looked up in the first tables and in all of them (lane F)."""

    def look() -> None:
        tagger.detect("Murugan Sunita Ravi Joshi 9876543210", NOBODY)
        for value in ("Jaipur Sunita Ravi Joshi", "Murugan Dhanasekar Selvam"):
            assert detect.in_name_tables(detect.names_in(f"Vizag {value}")[0])

    def read() -> int:
        return tagger._lexicon.cache_info().misses + tagger._first_lexicon.cache_info().misses

    look()
    before = read()
    look()
    assert read() == before


# ---- what is carried from one text of a person to the next (BLD-C265, lane A's read) --------------------------------


def readable(text: str, name: str, carried: str) -> list[int]:
    """The places in `text` where a letter of `name` stays readable, with `carried` hidden in the person's other texts."""
    found = detect.find(
        None, text, gatekeeper=False, directory=NOBODY, carried={carried: ("name", "patterns")}
    )
    hidden = {i for f in found for i in range(f.start, f.end)}
    places = [m.start() for m in re.finditer(re.escape(name), text)]
    assert places
    return [p for p in places if any(ch.isalpha() and p + i not in hidden for i, ch in enumerate(name))]


def readable_next(customer: str, text: str, carried: dict[str, tuple[str, str]]) -> list[str]:
    """The letters of `customer` that the person's next text shows, when it says the name alone and `text` carries its finds."""
    first = detect.find(None, text, gatekeeper=False, directory=NOBODY, carried=carried)
    names = {n for f in first if f.kind == "name" for n in (f.value, *detect.names_in(f.value))}
    known = {n: ("name", "patterns") for n in names if detect.in_name_tables(n)}
    later = f"{customer} rang again about it."
    found = detect.find(None, later, gatekeeper=False, directory=NOBODY, carried=known)
    hidden = {i for f in found for i in range(f.start, f.end)}
    return [ch for i, ch in enumerate(customer) if ch.isalpha() and i not in hidden]


@pytest.mark.parametrize(
    ("carried", "text", "name"),
    [
        ("Deepak", "Deepak Vabbureni Dipali Karmakar A Naqvi Sunita Joshi today.", "Sunita Joshi"),
        (
            "Deepak",
            "Deepak Vabbureni Dipali Karmakar A Naqvi Sunita Joshi today. Then Sunita Joshi left.",
            "Sunita Joshi",
        ),
        (
            "lakkemadu",
            "Sunita Vabbureni Joshi Dipali told lakkemadu. Sunita Vabbureni Joshi left.",
            "Sunita Vabbureni Joshi",
        ),
        # The carried value stands in a longer name now, which reaches over "A." into the next sentence.
        (
            "Jayapal Gowramma Vikas",
            "9876543210, A. Jaswinder Kapoor Jayapal Gowramma Vikas Joshi Mukesh Vijayan Gowda, Mukesh Vijayan Gowda,",
            "Mukesh Vijayan Gowda",
        ),
        (
            "Rani Annmary Somasundaram",
            "folio 2304992/67, Vinod Khan-J. Musunuri Rani Annmary Somasundaram Vinod Khan",
            "Vinod Khan",
        ),
        # The rules find the carried name by themselves now, exactly as it is carried,
        (
            "Shampa Chamkaur Puthiyaveettil",
            "folio 3906696/47, T. Shampa Chamkaur Puthiyaveettil Arun Bedi.",
            "Arun Bedi",
        ),
        # or with the next customer, who is named again in a sentence with no detail,
        (
            "D. Sushil",
            "ABCPK9020L D. Sushil Chitra Chhuanawma Sengupta N. Thangarajan left. Folio 0519636/85. Chitra Chhuanawma Sengupta,",
            "Chitra Chhuanawma Sengupta",
        ),
        # or they find that customer, beside a carried name, by themselves.
        (
            "N. Thangarajan",
            "mayilsamy ABCPK9020L D. Sushil Chitra Chhuanawma Sengupta N. Thangarajan venkateswararao satwinder. "
            "folio 0519636/85. Chitra Chhuanawma Sengupta,",
            "Chitra Chhuanawma Sengupta",
        ),
        (
            "Chinnaswamy Reena Raghavan",
            "9727571751, Chinnaswamy Reena Raghavan Arnav Varma. wrote Guwahati Chinnaswamy Reena Raghavan_",
            "Chinnaswamy",
        ),
        # "Dipali" is a find by itself now, so the carried value counts as found here, and it reaches the next sentence.
        ("Dipali. Sunita", "9876543210-Dipali. Sunita Vabbureni Joshi left.", "Sunita Vabbureni Joshi"),
    ],
)
def test_bld_c274_a_full_name_beside_a_carried_one_is_hidden_however_far_the_tables_read(
    carried: str, text: str, name: str
) -> None:
    """Beside a carried name only a name in our tables is hidden. One that the new names made longer was looked up whole, and
    "A Naqvi Sunita Joshi" is none: "Sunita Joshi", hidden before, could be read."""
    assert readable(text, name, carried) == []


@pytest.mark.parametrize(
    ("before", "now"),
    [
        ("Sunita Vabbureni Joshi", "Sunita Vabbureni Joshi Dipali"),
        ("Sunita Vabbureni Joshi Prasad", "Sunita Vabbureni Joshi Prasad Karmakar"),
    ],
)
def test_bld_c274_the_name_the_first_tables_read_is_carried_with_the_longer_one(
    before: str, now: str
) -> None:
    """Hidden as "Sunita Vabbureni Joshi" before. With "Dipali" known it is hidden as one name of four words, and the person's
    other texts still say the three."""
    assert before in detect.names_in(now)


@pytest.mark.parametrize(
    ("customer", "text"),
    [
        ("Naidu Shreya Anirudh", "Naidu Shreya Anirudh Vaithilingam Udayan 9876543210 called."),
        (
            "Pandey Dhruv",
            "A Meera twice Pandey Dhruv Andrew Zodinsanga_viswanath wahengbam, folio 5131961/30. viswanath wahengbam_",
        ),
        (
            "Jayant Ambalal Seth",
            "6236694065, Customer form Raxqzv Jayant Ambalal Seth Joshi Form Pillai SubhankarPillai Subhankar",
        ),
        ("Dutta Girish", "9876543210, Dutta Girish Mirchandani Lhamo"),
        ("reena rupankar joshi", "8138359940, reena rupankar joshi Siddiqui Madhuri-Joshi Madurai Sip"),
        ("D'Souza Ayaan", "folio 5131961/30 pravinchandra kazi D'Souza Ayaan a Sip"),
        ("Rajan Ishita", "9876543210, Rajan Ishita Rajan Ishita"),
    ],
)
def test_bld_c274_a_customer_hidden_in_one_text_is_hidden_in_the_persons_next_one(
    customer: str, text: str
) -> None:
    """Lane F's finds. Customers are typed one after another with no comma. The new tables know more of their names, so they
    are hidden as one longer name, and the next text says one customer alone."""
    assert readable_next(customer, text, {}) == []


@pytest.mark.parametrize(
    ("customer", "text", "carried"),
    [
        ("Ravi Ali", "Bank Ravi Ali iyer.", "iyer"),
        ("Ashok Bhatia", "Ashok Bhatia Qureshi Qureshi.", "Qureshi"),
        ("Rani Preeti Varma", "Rani Preeti Varma Patel, S. Khan", "Patel"),
        (
            "Rohit Menon",
            "Bhandari Anwar Aarya, Sudhir Vikas Hegde. Rohit Menon Bhandari Anwar Aarya",
            "Bhandari Anwar Aarya",
        ),
    ],
)
def test_bld_c274_a_name_beside_a_carried_one_is_not_joined_with_it(
    customer: str, text: str, carried: str
) -> None:
    """Each is hidden as a name of its own, so the next text that says the customer alone hides it. Looked for as one name,
    "Ravi Ali iyer", they would be one find, and "Ravi Ali" is a piece of a name the first tables knew."""
    assert readable_next(customer, text, {carried: ("name", "patterns")}) == []


@pytest.mark.parametrize(
    ("value", "names"),
    [
        ("pandey dhruv andrew zodinsanga", {"pandey dhruv", "andrew zodinsanga"}),
        ("Jayant Ambalal Seth Joshi", {"Jayant Ambalal Seth"}),
        # The last name can stand right after a first name, which is another customer's.
        ("Arulraj Meghali Bhat Vivek", {"Bhat Vivek"}),
        ("Biakzuala Salma Kamaldeep Mehta Abhinav", {"Kamaldeep Mehta", "Mehta Abhinav"}),
        ("Sunita Joshi Asha", {"Sunita Joshi", "Joshi Asha"}),
    ],
)
def test_bld_c274_a_name_in_either_order_is_looked_for_inside_a_row_of_names(
    value: str, names: set[str]
) -> None:
    assert names <= set(detect.names_in(value))


@pytest.mark.parametrize(
    ("value", "names"),
    [
        (
            "Jaipur Ravi Kumar Sharma",
            ["Ravi Kumar Sharma", "Kumar Sharma"],
        ),  # never "Ravi Kumar"; the tail is BLD-C269's
        ("Prasad Ravi Sharma", ["Ravi Sharma"]),  # "Prasad" is a first and a last name
        ("Jaipur Sunita, Joshi Asha", ["Joshi Asha"]),  # never across a comma
    ],
)
def test_bld_c274_a_piece_of_a_name_the_first_tables_knew_is_not_looked_for(
    value: str, names: list[str]
) -> None:
    """ "Ravi Kumar" of "Ravi Kumar Sharma" is mostly somebody else. Those names are read as before."""
    assert detect.names_in(value) == names


@pytest.mark.parametrize(
    "name", ["Lakkemadu-Dipali", "Lakkemadu-Sunita", "Lakkemadu_Dipali", "Lakkemadu/Dipali"]
)
def test_bld_c274_the_other_half_of_a_carried_name_with_a_hyphen_is_hidden(name: str) -> None:
    """The tables read "Dipali Karmakar" and the rest of the carried name was hidden only word by word."""
    assert readable(f"{name} Karmakar 9876543210 called.", name, name) == []


def test_bld_c274_an_everyday_half_of_a_carried_name_is_not_looked_for() -> None:
    """A value is looked for in the whole text, so "branch" would be hidden in every sentence."""
    text = "Sunita Joshi/branch 9876543210 called. The branch is late."
    found = detect.find(
        None, text, gatekeeper=False, directory=NOBODY, carried={"Joshi/branch": ("name", "reviewer")}
    )
    assert [f.value for f in found] == ["Sunita Joshi", "9876543210"]
