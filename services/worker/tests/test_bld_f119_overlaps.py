"""BLD-F119: two details that run into each other hide everything either of them hides (L-HIDE.detect, non-negotiables 2
and 4). A number can be in two kinds of digits with nothing between them, and whoever reads the finds keeps one of two
that overlap. And what the assistant quoted around a number stays hidden to its ends. Made-up numbers only."""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from itertools import pairwise
from typing import Any

import pytest

from convo import adapters as convo
from core.config import get_settings
from draft import adapters as draft
from hide import detect
from hide.detect import Found
from ideapage import withdraw
from pii import detect as tagger
from pii.patterns import Match, joined, scan
from pii.vectors import in_script, run_into
from similar import preview
from speech import adapters as speech
from submit import adapters as submit
from voice import service as voice

D = tagger.Directory().compile()
TEXTS = [run_into(random.Random(n)) for n in range(1_500)]
KNOWN = [
    "६५३४६ 75248 57447",
    "account no 6540 9511 5373 5600asha786@x.in",
    "account no 6540 9511 5373 5600asha@okaxis",
]


def covered(finds: Any) -> set[int]:
    return {i for f in finds for i in range(f.start, f.end)}


def tagged(text: str) -> list[tagger.Found]:
    return tagger.detect(text, D, people=False)


def test_bld_f119_finds_that_run_into_each_other_are_one() -> None:
    assert joined([(0, 11), (6, 17)]) == {0: (0, 17)}  # as long as each other: the first
    assert joined([(0, 10), (8, 25)]) == {1: (0, 25)}  # the longest
    assert joined([(0, 10), (8, 20), (18, 25), (30, 40)]) == {1: (0, 25)}
    assert joined([(0, 10), (10, 20)]) == {}  # side by side
    assert joined([(3, 8), (0, 10)]) == {}  # one covers the rest
    assert joined([]) == {}


# ---- everything found is hidden -----------------------------------------------------------------------------------


@pytest.mark.parametrize("text", KNOWN)
def test_bld_f119_the_whole_run_is_one_detail(text: str) -> None:
    whole = text.removeprefix("account no ")
    assert [f.value for f in detect.find(None, text, gatekeeper=False, names=False)] == [whole]
    if "okaxis" not in text:  # a UPI id is hidden, not tagged
        assert [f.value for f in tagged(text)] == [whole]


def test_bld_f119_no_piece_of_a_find_is_left_when_details_run_into_each_other() -> None:
    """Every place a rule finds is inside what is hidden, tagged or masked: for hiding the kinds it hides and UPI ids, for
    the tagger every find, for the mask at Send and in a draft their kinds."""
    domains = get_settings().kfin_domains
    for text in [*KNOWN, *TEXTS]:
        finds = scan(text, kfin_domains=domains)
        blocking = [f for f in finds if f.action == "block"]
        upi = [m.span() for _, rx in detect.config().extra for m in rx.finditer(text)]
        hidden = covered(detect.find(None, text, gatekeeper=False, names=False))
        assert covered(f for f in blocking if f.pattern_id in detect.config().from_patterns) <= hidden, text
        assert {i for s, e in upi for i in range(s, e)} <= hidden, text
        assert covered(finds) <= covered(tagged(text)), text
        assert covered(f for f in blocking if f.pattern_id in submit.HIDDEN_KIND) <= covered(
            submit.pattern_find(text)
        ), text
        assert covered(f for f in blocking if f.pattern_id in draft.KIND_OF) <= covered(draft.find(text)), (
            text
        )


def blocks(f: Match) -> bool:
    return f.action == "block"


MASKS: list[tuple[str, Callable[[str], str], Callable[[Match], bool], bool]] = [
    # (who, the masked copy, which finds it masks, whether a KFintech address is a customer's to it)
    ("a conversation", lambda t: convo.pattern_mask(t)[0], lambda _f: True, False),
    ("speech", lambda t: speech.hide_text(t).text, blocks, False),
    ("what goes to the speech service", speech.mask_for_service, lambda _f: True, True),
    ("a voice note", lambda t: voice.leave_out_blocked(t)[0], blocks, False),
    ("a match card", preview.mask_text, blocks, True),
    ("a withdrawal's reason", withdraw.masked_reason, blocks, True),
]
MASK = re.compile(r"(?:[A-Z][A-Za-z ()]*|)••••\S{0,2}|\[[A-Za-z ()]+ left out\]")


@pytest.mark.parametrize(("who", "mask", "takes", "every_domain"), MASKS, ids=[m[0] for m in MASKS])
def test_bld_f119_the_other_masked_copies_show_no_digit_of_a_find(
    who: str, mask: Callable[[str], str], takes: Callable[[Match], bool], every_domain: bool
) -> None:
    for text in [*KNOWN, *TEXTS]:
        finds = scan(text, kfin_domains=[] if every_domain else get_settings().kfin_domains)
        inside = covered(f for f in finds if takes(f))
        left = sum(ch.isdigit() for i, ch in enumerate(text) if i not in inside)
        assert sum(ch.isdigit() for ch in MASK.sub("", mask(text))) <= left, (who, text, mask(text))


# ---- what the assistant or the desk found around a number ------------------------------------------------------------


def around(quote: str, *, before: str = "Send the form to ", after: str = " today.") -> str:
    """The text with each detail as [kind], when the assistant quoted `quote`."""
    text = f"{before}{quote}{after}"
    gate = [Found(len(before), len(before) + len(quote), "name", quote, "gatekeeper")]
    found = detect.find(None, text, gatekeeper=False, names=False, gate=gate)
    assert all(text[f.start : f.end] == f.value for f in found)
    assert all(a.end <= b.start for a, b in pairwise(found))
    out = text
    for f in reversed(found):
        out = out[: f.start] + f"[{f.kind}]" + out[f.end :]
    return out.removeprefix(before).removesuffix(after)


@pytest.mark.parametrize("script", [str, in_script])
@pytest.mark.parametrize(
    ("quote", "shows"),
    [
        ("Flat 12, Shanti Nagar, Jaipur, 9876500012", "[name], [phone]"),
        ("Flat 12, Shanti Nagar, 98765 00012, 5th floor", "[name], [phone], [name]"),
        ("9876500012, शांति नगर, मुंबई की गली", "[phone], [name]"),  # its last vowel sign too
        ("9876500012", "[phone]"),
    ],
)
def test_bld_f119_what_is_left_of_a_quote_beside_a_number_is_hidden(
    script: Callable[[str], str], quote: str, shows: str
) -> None:
    assert around(script(quote)) == shows


@pytest.mark.parametrize(
    ("quote", "shows"),
    [
        ("folio 4125557/89", "folio [folio]"),
        ("Folio number: 4125557/89", "Folio number: [folio]"),
        ("फोलियो नंबर ४१२५५५७/८९", "फोलियो नंबर [folio]"),
        ("PAN ABCPK1234F and folio 4125557/89", "PAN [pan] and folio [folio]"),
        ("a/c 412555778899", "a/c [account]"),
        # A name, an address or another word beside the number is not on the list, and stays hidden.
        ("customer Rameshbhai, mobile 9876500012", "customer [name], mobile [phone]"),
        ("A. K. Rameshbhai, PAN ABCPK1234F", "[name], PAN [pan]"),
        ("Shanti Nagar PAN ABCPK1234F", "[name] PAN [pan]"),
        ("diabetic, folio 4125557/89", "[name], folio [folio]"),
    ],
)
def test_bld_f119_the_words_beside_a_number_are_no_detail(quote: str, shows: str) -> None:
    """A value the assistant found is hidden again all over the idea: "folio" must not be one."""
    assert around(quote) == shows


@pytest.mark.parametrize("script", [str, in_script])
@pytest.mark.parametrize(
    ("text", "quote", "hidden"),
    [
        (
            "The client has 2 folios 4125557/89 and calls 2 times a day.",
            "2 folios 4125557/89",
            ["4125557/89"],
        ),
        ("Call 9876543210 / 11 about the 11 forms", "9876543210 / 11", ["9876543210"]),
        # Three digits can be a house number or a piece of a longer number, and so can one beside a name or an address.
        ("It is 463 folio 4125557/89", "463 folio 4125557/89", ["463", "4125557/89"]),
        (
            "12, 9876500012, Shanti Nagar",
            "12, 9876500012, Shanti Nagar",
            ["12", "9876500012", "Shanti Nagar"],
        ),
        (
            "338-फोलियो 69705871 / Shanti Nagar",
            "338-फोलियो 69705871 / Shanti Nagar",
            ["338", "69705871", "Shanti Nagar"],
        ),
    ],
)
def test_bld_f119_a_count_beside_a_number_is_no_detail(
    script: Callable[[str], str], text: str, quote: str, hidden: list[str]
) -> None:
    """Lane A's find: the "2" of the quote was a value the assistant found, so every "2" of the idea went with it."""
    text, quote = script(text), script(quote)
    at = text.index(quote)
    gate = [Found(at, at + len(quote), "account", quote, "gatekeeper")]
    once = detect.find(None, text, gatekeeper=False, names=False, gate=gate)
    known = {f.value: (f.kind, f.found_by) for f in once if f.found_by == "gatekeeper"}
    again = detect.find(None, text, gatekeeper=False, names=False, gate=gate, known=known)
    assert [f.value for f in again] == [script(h) for h in hidden]


SITE = "https://example.org/lookup"
NAMED = tagger.Directory(
    employee_names={"meera joshi": "00000000-0000-4000-8000-000000000001"},
    clients={"Nirmal Bang": "CLIENT_PARTNER", "Axis Mutual Fund": "CLIENT_AMC"},
    never_person={"nirmal bang", "axis mutual fund", "kfinkart"},
).compile()


@pytest.mark.parametrize(
    ("text", "read_as_people", "tags"),
    [
        # What the name model reads as one person, and what is tagged: the name too, not only the number.
        (
            "Investor फोलियो 2802037 Rakesh is late",
            ["फोलियो 2802037 Rakesh"],
            [("FOLIO_NUMBER", "2802037"), ("PERSON", "Rakesh")],
        ),
        ("Asha ९७६२६७१६११, ", ["Asha ९७६२६७१६११"], [("PERSON", "Asha"), ("PHONE", "९७६२६७१६११")]),
        (
            "Folio ८३६५८७१७ Sunita Joshi",
            ["Folio ८३६५८७१७ Sunita Joshi"],
            [("FOLIO_NUMBER", "८३६५८७१७"), ("PERSON", "Sunita Joshi")],
        ),
        # With no space before the number, a client and a colleague have no find of their own.
        (
            "Nirmal Bang९८५३०३५५६०",
            ["Nirmal Bang९८५३०३५५६०"],
            [("CLIENT_PARTNER", "Nirmal Bang"), ("PHONE", "९८५३०३५५६०")],
        ),
        (
            "Meera Joshi९८५३०३५५६० called",
            ["Meera Joshi९८५३०३५५६०"],
            [("KFIN_EMPLOYEE", "Meera Joshi"), ("PHONE", "९८५३०३५५६०")],
        ),
        # An address that starts in a client's name: the rest of the name keeps the client's tag.
        ("Axis Mutual Fund-asha५८@x.in", [], [("CLIENT_AMC", "Axis Mutual"), ("EMAIL", "Fund-asha५८@x.in")]),
        # A part of a colleague's name ranks with the people's, so a whole name beside it stays whole.
        (
            "Thangaraj Muthusamy-Meera Joshi.asha11@x.in",
            ["Thangaraj Muthusamy-Meera"],
            [("PERSON", "Thangaraj Muthusamy-Meera"), ("EMAIL", "Joshi.asha11@x.in")],
        ),
        # The platform's own references and what is never a person stay as they are.
        ("group CL-0010 ९८५३०३५५६०", ["CL-0010 ९८५३०३५५६०"], [("PHONE", "९८५३०३५५६०")]),
        ("folio 2802038 M13 is not", ["2802038 M13"], [("FOLIO_NUMBER", "2802038")]),
        ("Kfinkart ९८५३०३५५६०", ["Kfinkart ९८५३०३५५६०"], [("PHONE", "९८५३०३५५६०")]),
        # A web address is no name. What stands beside it is, and so is a name our tables know in it.
        (f"{SITE}?pan=ABCPK1034F", [f"{SITE}?pan=ABCPK1034F"], [("PAN", "ABCPK1034F")]),
        ("example.org/a?pan=ABCPK1034F&b=c", ["example.org/a?pan=ABCPK1034F&b=c"], [("PAN", "ABCPK1034F")]),
        (f"{SITE}?mobile=9876543210&b=c", [f"{SITE}?mobile=9876543210&b=c"], [("PHONE", "9876543210")]),
        (f"{SITE}/folio/4125557/89", [f"{SITE}/folio/4125557/89"], [("FOLIO_NUMBER", "4125557/89")]),
        (f"{SITE}?email=asha@x.in&b=c", [f"{SITE}?email=asha@x.in&b=c"], [("EMAIL", "asha@x.in")]),
        (
            "Sunita Joshi example.org?pan=ABCPK1034F",
            ["Sunita Joshi example.org?pan=ABCPK1034F"],
            [("PERSON", "Sunita Joshi"), ("PAN", "ABCPK1034F")],
        ),
        (
            f"Rakesh {SITE}?pan=ABCPK1034F Asha",
            [f"Rakesh {SITE}?pan=ABCPK1034F Asha"],
            [("PERSON", "Rakesh"), ("PAN", "ABCPK1034F"), ("PERSON", "Asha")],
        ),
        (
            f"{SITE}?pan=ABCPK1034F&name=Sunita%20Joshi",
            [f"{SITE}?pan=ABCPK1034F&name=Sunita%20Joshi"],
            [("PAN", "ABCPK1034F"), ("PERSON", "Sunita%20Joshi")],
        ),
        (
            "kumar://9876543210/Sunita",
            ["kumar://9876543210/Sunita"],
            [("PHONE", "9876543210"), ("PERSON", "Sunita")],
        ),
        (
            "www.example.org/kumar/Rakesh/a?pan=ABCPK1034F",
            ["www.example.org/kumar/Rakesh/a?pan=ABCPK1034F"],
            [("PERSON", "kumar/Rakesh"), ("PAN", "ABCPK1034F")],
        ),
        (
            "www.example.org/kumar?pan=ABCPK1034F",
            ["www.example.org/kumar?pan=ABCPK1034F"],
            [("PAN", "ABCPK1034F")],
        ),
        ("Dr.Rakesh/९८५३०३५५६०", ["Dr.Rakesh/९८५३०३५५६०"], [("PERSON", "Rakesh"), ("PHONE", "९८५३०३५५६०")]),
    ],
)
def test_bld_f119_nn2_a_name_read_together_with_a_number_is_tagged_beside_it(
    monkeypatch: pytest.MonkeyPatch, text: str, read_as_people: list[str], tags: list[tuple[str, str]]
) -> None:
    people = [tagger.Found(text.index(v), text.index(v) + len(v), "PERSON", v, 5) for v in read_as_people]
    monkeypatch.setattr(tagger, "_people", lambda *_a: people)
    found = tagger.detect(text, NAMED)
    assert [(f.type, f.value) for f in found] == tags
    assert all(text[f.start : f.end] == f.value for f in found)


def test_bld_f119_a_web_address_is_known_with_its_scheme_its_www_or_its_ending() -> None:
    addresses = [
        SITE,
        "(http://x/y)",
        "www.example.org",
        "example.org",
        "kfintech.com:8080/a?b=c",
        "forms.gle/Ab12",
    ]
    for text in addresses:
        assert tagger.web_addresses(f"See {text} now") == [(4, 4 + len(text))], text
    for text in ("Dr.Rakesh/Asha", "c/o Sunita.Joshi", "4125557/89", "R07/R08", "Verma.incharge"):
        assert tagger.web_addresses(f"See {text} now") == [], text


def test_bld_f119_what_is_left_over_stops_at_the_end_of_the_place_that_reaches_furthest() -> None:
    """One place in another: a number, or a name, in its web address (lane C)."""
    text = "https://example.org/R07?ref=Kiran-Rao&x=abc"
    assert tagger.left_over(0, text, [(0, len(text)), (28, 37)]) == []
    assert tagger.left_over(5, f"Asha {text} Rao", [(10, 10 + len(text)), (38, 47)]) == [
        (5, 9, "Asha"),
        (11 + len(text), 14 + len(text), "Rao"),
    ]


def test_bld_f119_a_web_address_with_a_pan_in_it_hides_the_pan_alone() -> None:
    """With the real name model, which reads the whole address as one name for 133 of these 900 PANs."""
    for n in range(100, 1000):
        pan = f"ABCPK{n}4F"
        found = detect.find(None, f"{SITE}?pan={pan}", gatekeeper=False, directory=NAMED)
        assert [(f.kind, f.value) for f in found] == [("pan", pan)]


@pytest.mark.parametrize("script", [str, in_script])
def test_bld_f119_the_name_beside_a_folio_hides_and_the_word_folio_stays(
    script: Callable[[str], str],
) -> None:
    """With the real name model: it reads "Folio ८३६५८७१७ Sunita Joshi" as one name."""
    text = script("Folio 83658717 Sunita Joshi called twice.")
    found = detect.find(None, text, gatekeeper=False, directory=NAMED)
    assert [(f.kind, f.value) for f in found] == [("folio", script("83658717")), ("name", "Sunita Joshi")]


@pytest.mark.parametrize("script", [str, in_script])
def test_bld_f119_a_date_of_birth_read_as_part_of_a_name_hides_with_it(
    monkeypatch: pytest.MonkeyPatch, script: Callable[[str], str]
) -> None:
    """Hiding has no kind for a date of birth, so it must not take one out of a name: r8 hid this one, whose digits its
    rules did not know (lane E). The model gets a tag for each."""
    born, folio = script("12-04-1961"), "folio 4125557/89"
    text = f"born {born} - Kiran Rao, {folio}"
    value = f"{born} - Kiran Rao"
    monkeypatch.setattr(tagger, "_people", lambda *_a: [tagger.Found(5, 5 + len(value), "PERSON", value, 5)])
    monkeypatch.setattr(tagger, "_pair_people", lambda *_a: [])
    hidden = detect.find(None, text, gatekeeper=False, directory=D)
    assert [(f.kind, f.value) for f in hidden] == [("name", value), ("folio", "4125557/89")]
    assert [(f.type, f.value) for f in tagger.detect(text, D)] == [
        ("DATE_OF_BIRTH", born),
        ("PERSON", "Kiran Rao"),
        ("FOLIO_NUMBER", "4125557/89"),
    ]


def test_bld_f119_the_words_beside_a_number_are_a_short_list_with_no_name_in_it() -> None:
    words = (tagger.NAMES_DIR / "ordinary.txt").read_text(encoding="utf-8").split()
    assert len(words) == len(set(words)) <= 100 and all(len(w) > 1 for w in words)
    listed = {w.casefold() for w in tagger._ordinary()[1]}
    for names in (*tagger._lexicon(), *tagger._deva_lexicon()):
        assert not listed & names
