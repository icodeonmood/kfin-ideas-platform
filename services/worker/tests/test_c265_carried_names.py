"""BLD-C265 (L-HIDE.detect, L-HIDE.rules/2): a value hidden in one of a person's texts on an idea is hidden in their next
texts on it ("carried"). These are the rules on the words alone; who a value belongs to and what is stored are in
`test_c265_carry_db.py`.

What a person chose to hide carries always. What only the rules found carries when it is a given name and a surname in our
own tables: the rules also take reason codes, fund houses and branches for names, and a wrong find must not spread. For the
same reason a carried value hides a name beside it only when that name passes the same test.

Synthetic values only (non-negotiable 11)."""

from __future__ import annotations

import pytest

from hide import detect
from pii.detect import Directory

NAME = "Sunita Joshi"
FOUND = ("name", "patterns")
PEOPLE = Directory().compile()

# Each is taken for a customer's name today when another hidden detail is in its sentence.
ORDINARY = ["Groww", "Vizag branch", "R07", "Bajaj Finserv", "Aditya Birla", "Angel One"]
BESIDE = [
    "{name} asked {other} about the refund.",
    "{other} told {name} to wait a week.",
    "{name} called about {other} again.",
]


def _names(text: str, **kw: object) -> list[str]:
    found = detect.find(None, text, gatekeeper=False, directory=PEOPLE, **kw)  # type: ignore[arg-type]
    return [f.value for f in found if f.kind == "name"]


# ---- which found names carry -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Sunita Joshi",
        "Joshi Sunita",
        "SUNITA JOSHI",
        "sunita joshi",
        "Ravi Kumar Sharma",
        "Meera  Rao",
        "रवि शर्मा",
    ],
)
def test_bld_c265_a_given_name_and_a_surname_in_our_tables_is_a_persons_name(name: str) -> None:
    assert detect.in_name_tables(name)


@pytest.mark.parametrize(
    "words",
    [
        "Sunita", "Joshi", "", "Groww", "R07", "Vizag", "Vizag branch", "Bajaj Finserv", "Aditya Birla", "Angel One",
        "Transaction Slip", "Flexi Cap Fund", "Anand Rathi", "Max Life", "Karol Bagh", "Vabbureni Muthusamy",
        "Sunita Joshi Associates", "Sunita Meera", "Joshi Sharma", "रवि", "शर्मा",
    ],
)  # fmt: skip
def test_bld_c265_anything_else_the_rules_took_for_a_name_is_not(words: str) -> None:
    assert not detect.in_name_tables(words)


# ---- where a carried value is hidden -----------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["Sunita Joshi", "sunita joshi", "SUNITA JOSHI"])
def test_bld_c265_a_carried_name_is_hidden_alone_and_in_any_case(typed: str) -> None:
    text = f"We told {typed} to wait a week."
    assert _names(text) == []  # nothing else to hide in the sentence: the gap
    assert _names(text, carried={NAME: FOUND}) == [typed]


def test_bld_c265_a_carried_name_is_not_hidden_inside_a_longer_word_or_by_half() -> None:
    assert _names("Ask Sunita Joshipura about it.", carried={NAME: FOUND}) == []
    assert _names("Sunita called again.", carried={NAME: FOUND}) == []


@pytest.mark.parametrize(
    ("hidden_as", "text", "found"),
    [
        ("Asha", "Asha called again.", ["Asha"]),
        ("Asha", "ASHA called again.", ["ASHA"]),
        ("Asha", "mujhe asha hai ki refund aayega", []),  # "asha" is also "hope"
        ("ASHA", "Asha called again.", ["Asha"]),
        ("asha", "Asha called again.", ["Asha"]),
        ("asha", "asha called again", ["asha"]),
        ("आशा", "आशा ने फिर फोन किया।", ["आशा"]),
    ],
)
def test_bld_c265_one_word_hidden_with_a_capital_matches_only_with_one(
    hidden_as: str, text: str, found: list[str]
) -> None:
    assert _names(text, carried={hidden_as: FOUND}) == found


@pytest.mark.parametrize("kind", ["folio", "pan", "phone", "email"])
def test_bld_c265_the_capital_counts_for_names_only(kind: str) -> None:
    """Any other kind someone chose to hide is matched in any case, as every hidden value is today."""
    found = detect.find(
        None, "ref kx-77-ab came twice", gatekeeper=False, directory=PEOPLE, carried={"KX-77-AB": (kind, "patterns")}
    )  # fmt: skip
    assert [(f.kind, f.value) for f in found] == [(kind, "kx-77-ab")]


# ---- what a carried value does to the words beside it --------------------------------------------------------------


@pytest.mark.parametrize("other", ORDINARY)
@pytest.mark.parametrize("sentence", BESIDE)
def test_bld_c265_an_ordinary_word_beside_a_carried_name_stays_as_typed(sentence: str, other: str) -> None:
    text = sentence.format(name=NAME, other=other)
    assert _names(text) == []
    assert (
        len(_names(text, known={NAME: FOUND})) == 2
    )  # a detail of this text takes the word beside it, as today
    assert _names(text, carried={NAME: FOUND}) == [NAME]


@pytest.mark.parametrize("sentence", BESIDE)
def test_bld_c265_a_second_name_in_our_tables_beside_a_carried_one_is_hidden(sentence: str) -> None:
    text = sentence.format(name=NAME, other="Farhan Qureshi")
    assert sorted(_names(text, carried={NAME: FOUND})) == ["Farhan Qureshi", NAME]


@pytest.mark.parametrize("other", ORDINARY)
def test_bld_c265_another_detail_in_the_sentence_hides_the_names_beside_it_as_today(other: str) -> None:
    text = f"Folio 12345678/89: {NAME} called about {other} again."
    today = _names(text)
    assert len(today) == 2
    assert _names(text, carried={NAME: FOUND}) == today


def test_bld_c265_a_carried_number_counts_as_a_detail_for_the_names_beside_it() -> None:
    text = "The statement for 1234567/89 went to Kiran Raxqzv."
    assert _names(text) == []  # no word "folio" near the number, so the rules leave both
    assert _names(text, carried={"1234567/89": ("folio", "patterns")}) == ["Kiran Raxqzv"]


def test_bld_c265_a_detail_hidden_by_the_desk_or_the_assistant_counts_as_today() -> None:
    text = f"{NAME} called about Groww again."
    for found_by in ("reviewer", "gatekeeper"):
        known = {NAME: ("name", found_by)}
        assert _names(text, known=known) == [NAME, "Groww"]
        assert _names(text, known=known, carried={NAME: FOUND}) == [NAME, "Groww"]


def test_bld_c265_a_colleague_with_the_same_surname_stays_readable() -> None:
    people = Directory(employee_names={"meera joshi": "00000000-0000-4000-8000-000000000001"}).compile()
    text = f"{NAME} called Meera Joshi about it."
    found = detect.find(None, text, gatekeeper=False, directory=people, carried={NAME: FOUND})
    assert [f.value for f in found] == [NAME]


def test_bld_c265_nothing_carried_changes_nothing() -> None:
    for text in (
        f"{NAME} called about Groww again.",
        f"Folio 12345678/89 belongs to {NAME}.",
        "The form is late.",
    ):
        assert _names(text, carried={}) == _names(text)


def test_bld_c265_a_name_hidden_beside_a_carried_one_is_hidden_in_every_sentence_at_once() -> None:
    """The next save would find it in both places, because by then the text has a detail for it."""
    text = f"{NAME} called with Farhan Qureshi. Farhan Qureshi told Groww."
    assert _names(text, carried={NAME: FOUND}) == [NAME, "Farhan Qureshi", "Farhan Qureshi"]


def test_bld_c265_a_carried_name_the_rules_find_a_piece_of_is_hidden_whole() -> None:
    text = "Folio 12345678/89 belongs to Kiran raxqzv and Groww."
    assert "Kiran" in _names(text) and "Kiran raxqzv" not in _names(text)
    found = detect.find(
        None, text, gatekeeper=False, directory=PEOPLE, carried={"Kiran Raxqzv": ("name", "patterns")}
    )
    whole = [f for f in found if f.value == "Kiran raxqzv"]
    assert [f.carried for f in whole] == [
        False
    ]  # the rules found part of it here, so it is a detail of this text
    assert {f.value for f in found} >= set(_names(text)) - {"Kiran"}


@pytest.mark.parametrize("found_by", ["gatekeeper", "reviewer"])
def test_bld_c265_the_rest_of_a_carried_name_is_hidden_beside_a_piece_found_already(found_by: str) -> None:
    """Lane A's case. The piece stays as the assistant or the desk found it: that one is hidden for everyone."""
    text = "kiran raxqzv waits."  # nothing the rules read as a name here
    assert detect.people_in(None, text, PEOPLE) == []
    piece = detect.Found(0, 5, "name", "kiran", found_by)
    found = detect.find(
        None, text, gatekeeper=False, directory=PEOPLE, gate=[piece], carried={"Kiran Raxqzv": FOUND}
    )
    assert [(f.value, f.found_by, f.carried) for f in found] == [
        ("kiran", found_by, False), ("raxqzv", "patterns", True),
    ]  # fmt: skip


def test_bld_c265_only_what_needed_another_text_is_marked_as_carried() -> None:
    text = f"Folio 12345678/89 belongs to Meena Iyer. Then {NAME} met Farhan Qureshi."
    found = detect.find(None, text, gatekeeper=False, directory=PEOPLE, carried={NAME: FOUND})
    assert [(f.value, f.carried) for f in found] == [
        ("12345678/89", False), ("Meena Iyer", False), (NAME, True), ("Farhan Qureshi", True),
    ]  # fmt: skip
    # Since BLD-C269 a name the text hides beside its folio is found where the text says it again, and the names beside it
    # there: none of them needs another text.
    text = f"Folio 12345678/89 belongs to {NAME}. Then {NAME} met Farhan Qureshi."
    found = detect.find(None, text, gatekeeper=False, directory=PEOPLE, carried={NAME: FOUND})
    assert [(f.value, f.carried) for f in found] == [
        ("12345678/89", False), (NAME, False), (NAME, False), ("Farhan Qureshi", False),
    ]  # fmt: skip


def test_bld_c265_only_the_carried_names_the_text_can_hold_are_looked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file can carry hundreds of names, and each needs a pattern of its own: too slow for every autosave."""
    looked: list[str] = []
    places = detect.value_places

    def counted(text: str, value: str) -> list[tuple[int, int]]:
        looked.append(value)
        return places(text, value)

    monkeypatch.setattr(detect, "value_places", counted)
    others = [f"{a}{b}aro Raxqzv" for a in "BCDFGHJKLM" for b in "aeiou"]
    numbers = {"1234567890123456": ("account", "patterns")}
    carried = {name: FOUND for name in others} | {NAME: FOUND} | numbers
    assert _names(f"We told {NAME} to wait a week.", carried=carried) == [NAME]
    assert looked == [NAME]
    looked.clear()  # a number typed with other gaps is looked for too (BLD-C275)
    detect.carried_finds("Account 1234 5678-9012 3456 is late.", carried)
    assert looked == ["1234567890123456"]


# ---- a copy that is masked already ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("Folio ••••89 belongs to Kiran Raxqzv.", ["Kiran Raxqzv"]),
        ("Kiran Raxqzv called from Phone ••••10.", ["Kiran Raxqzv"]),
        ("Folio ••••89 is late. Kiran Raxqzv called.", []),
        ("Name ••••hi told Groww and Farhan Qureshi.", ["Farhan Qureshi"]),
        ("Folio ••••89 and Name ••••hi called.", []),
        ("Folio •••• belongs to Name ••••.", []),
    ],
)
def test_bld_c265_a_mask_in_a_copy_counts_as_the_detail_it_stands_for(text: str, names: list[str]) -> None:
    """The English copy of a message is kept masked only. A name's mask hides only another name in our tables, as a carried
    name does, and a mask is never masked again."""
    assert _names(text) == []
    assert _names(text, masked=True) == names


@pytest.mark.parametrize(
    "text",
    [
        "Phone ••••9876543210 is mine.",
        "Phone ••••91 98765 43210 is mine.",
        "Call 9876543210 98765 43210 Kiran Raxqzv Phone ••••10",
        "Email ••••4F 12345678/89 and phone 98765 43210",
        "Folio ••••Sunita Joshi rang from 9876543210.",
        "Name ••••रवि शर्मा ने 9876543210 से फोन किया।",
        "Name ••••9876543210after six.",
    ],
)
def test_bld_c265_a_mask_never_keeps_readable_what_was_hidden_beside_it_before(text: str) -> None:
    """Lane B's case: four dots someone typed against a value look like a mask. And a name the rules read together with the
    mask after it ("Kiran Raxqzv Phone ••••10") is hidden up to the mask."""

    def hidden(masked: bool) -> set[int]:
        found = detect.find(None, text, gatekeeper=False, directory=PEOPLE, masked=masked)
        return {at for f in found for at in range(f.start, f.end)}

    masks = {at for m in detect._masks_in(text) for at in range(m.start, m.end)}
    before = hidden(masked=False) - masks
    assert before and {at for at in before if not text[at].isspace()} <= hidden(masked=True)


def test_bld_c265_a_masked_number_typed_against_a_word_is_still_a_mask() -> None:
    """ "9876543210after six" is stored as "Phone ••••10after six"."""
    text = "Phone ••••10after six, Kiran Raxqzv called."
    assert _names(text, masked=True) == ["Kiran Raxqzv"]


@pytest.mark.parametrize(
    ("typed", "label", "tail"),
    [
        ("Folio", "Folio", "89"), ("folio", "Folio", "89"), ("Folio number", "Folio", "89"), ("PAN", "PAN", "4F"),
        ("Pan", "PAN", "4F"), ("Phone", "Phone", "10"), ("Email", "Email", "om"), ("Account", "Account", "12"),
        ("Aadhaar", "Aadhaar", "23"), ("Aadhar", "Aadhaar", "23"),
    ],
)  # fmt: skip
@pytest.mark.parametrize(
    "sentence",
    [
        "{it} belongs to {name}. Groww replied.",
        "{it} is for {name}.",
        "{name} called about {it}.",
        "The branch called. {it} is late for {name}.",
    ],
)
def test_bld_c265_the_word_typed_before_a_number_stays_in_a_copy(
    sentence: str, typed: str, label: str, tail: str
) -> None:
    """ "Folio 12345678/89" is stored as "Folio Folio ••••89", and the names model can read the three as one name. The copy
    has no words behind it and no "Show it", so nobody could put the word back (lane B)."""
    text = sentence.format(it=f"{typed} {label} ••••{tail}", name=NAME)
    assert _names(text, masked=True) == [NAME]


@pytest.mark.parametrize(
    ("number", "left"), [("3344 5566 7788", "3344 5566"), ("३३४४ ५५६६ ७७८८", "३३४४ ५५६६")]
)
def test_bld_c265_the_rest_of_a_carried_number_is_hidden_beside_what_the_assistant_found(
    number: str, left: str
) -> None:
    """As for every other find that runs into a better one (BLD-F119)."""
    text = f"The number is {number} Asha today."
    quote = text[text.index(left) + len(left) + 1 : text.index(" today")]
    at = text.index(quote)
    found = detect.find(
        None,
        text,
        gatekeeper=False,
        directory=PEOPLE,
        gate=[detect.Found(at, at + len(quote), "name", quote, "gatekeeper")],
        carried={"334455667788": ("account", "reviewer")},
    )
    assert [(f.value, f.kind, f.carried) for f in found] == [(left, "account", True), (quote, "name", False)]


@pytest.mark.parametrize(
    ("quote", "hidden"),
    [
        ("is 4125557", ["is 4125557"]),
        ("557/89 and", ["4125", "557/89 and"]),
        ("number", ["number", "4125557/89"]),
    ],
)
def test_bld_c265_one_or_two_digits_left_of_a_carried_number_are_no_detail(
    quote: str, hidden: list[str]
) -> None:
    """They would be hidden wherever they stand in the text (lane A)."""
    text = "The number is 4125557/89 and 89 forms wait."
    at = text.index(quote)
    found = detect.find(
        None,
        text,
        gatekeeper=False,
        directory=PEOPLE,
        gate=[detect.Found(at, at + len(quote), "name", quote, "gatekeeper")],
        carried={"4125557/89": ("folio", "reviewer")},
    )
    assert [f.value for f in found] == hidden


@pytest.mark.parametrize("word", ["Customer", "का"])
def test_bld_c265_a_word_people_say_beside_a_number_is_no_name_in_a_copy(word: str) -> None:
    """The one list of such words is BLD-F119's, `pii/names/ordinary.txt` (lane A)."""
    assert _names(f"PAN ••••4F {word} Email ••••om called.", masked=True) == []
    assert _names(f"{word} Folio ••••89 belongs to {NAME}.", masked=True) == [NAME]


@pytest.mark.parametrize("digits", ["12", "4/7", "2026", "४/७"])
def test_bld_f121_digits_beside_a_mask_are_no_name_in_a_copy(digits: str) -> None:
    """The name model reads "Kiran PAN ••••4F 4/7" as one person. A copy has no "Show it" to put the "4/7" back (lane A)."""
    assert _names(f"Kiran PAN ••••4F {digits} closed is late", masked=True) == ["Kiran"]
    assert "344859" in _names("Kiran PAN ••••4F 344859 is late", masked=True)  # it may be a customer's


def test_bld_c265_nothing_changes_in_a_text_with_no_mask_in_it() -> None:
    for text in (f"Folio 12345678/89 belongs to {NAME}. Groww replied.", f"{NAME} called about Groww."):
        assert _names(text, masked=True) == _names(text)


# ---- with the digits of an Indian script (BLD-F119) ----------------------------------------------------------------


def test_bld_c265_a_carried_number_is_found_in_the_digits_of_either_script() -> None:
    deva = "१२३४५६७/८९"
    for hidden, typed in (("1234567/89", deva), (deva, "1234567/89")):
        (f,) = detect.find(
            None,
            f"The branch says {typed} again.",
            gatekeeper=False,
            directory=PEOPLE,
            carried={hidden: ("folio", "patterns")},
        )
        assert (f.value, f.carried) == (typed, True)


def test_bld_c265_a_mask_that_ends_in_indian_digits_is_a_mask_and_dots_before_a_number_are_not() -> None:
    assert _names("Folio ••••८९ belongs to Kiran Raxqzv.", masked=True) == ["Kiran Raxqzv"]
    text = "Phone ••••९८७६५४३२१० is mine."
    found = detect.find(None, text, gatekeeper=False, directory=PEOPLE, masked=True)
    assert [f.value for f in found] == ["९८७६५४३२१०"]
