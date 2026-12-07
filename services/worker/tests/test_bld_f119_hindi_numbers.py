"""BLD-F119, L-HIDE.detect, non-negotiables 2 and 4: a number written in Hindi is found like one in English, whether
the word beside it is Hindi ("फोलियो", "खाता", "khata") or the digits are ("९८७६…"). The shared vectors
(`pii/vectors.py`) hold both engines to every word and every script; these are the callers: what hides, what the masks
read, what the log refuses, and what must stay as typed. No database. Numbers are made up at run time."""

from __future__ import annotations

import random
import re
import time
from collections.abc import Callable
from dataclasses import replace

import generators as g
import pytest

from hide import backfill, detect
from pii.detect import Directory
from pii.detect import detect as tag_finds
from pii.log_rules import value_patterns
from pii.patterns import Rules, context_regex, fold_digits, load_rules, scan
from pii.vectors import SCRIPT_ZEROS, build, in_script
from tests import chance

D = Directory().compile()
ADDED_IN_ENGLISH_LETTERS = {
    "accounts", "accnt", "acc", "folios", "birthdate",
    "khata", "khaata", "khate", "khaate", "khaton", "khaaton", "foliyo", "dmat", "d-mat", "de-mat", "dimat",
    "janm", "janam", "janma", "janmdin", "janamdin", "janmtithi", "janamtithi", "paidaish",
}  # fmt: skip


def digits(n: int, first: str = "1") -> str:
    """`n` digits starting with 1, so never by chance an Aadhaar number or a phone as well."""
    return chance.rng.choice(first) + "".join(chance.rng.choice("0123456789") for _ in range(n - 1))


R8_REGEX = {
    "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "bank_account": r"(?<![0-9])[0-9]{9,18}(?![0-9])",
    "folio": r"(?<![0-9])[0-9]{6,15}(?:/[0-9]{1,2})?(?![0-9])",
}


def r8_rules() -> Rules:
    """The rules as r8 had them: today's without the digits and the words in other scripts, without the words added in
    English letters, and with the three regexes BLD-F119 changed as they were."""
    rules = load_rules()
    patterns = []
    for p in rules.patterns:
        words = tuple(w for w in p.words if w.isascii() and w not in ADDED_IN_ENGLISH_LETTERS)
        patterns.append(
            replace(
                p,
                regex=re.compile(R8_REGEX[p.id]) if p.id in R8_REGEX else p.regex,
                words=words,
                context=context_regex(words, "", []) if words else None,
            )
        )
    return replace(rules, patterns=tuple(patterns), digits={})


def hidden(text: str) -> list[tuple[str, str]]:
    return [(f.kind, f.value) for f in detect.find(None, text, gatekeeper=False, directory=D)]


# ---- what hides ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "kind", "n"),
    [
        ("फोलियो ", "folio", 8),
        ("फ़ोलियो नंबर ", "folio", 8),  # the nukta as its own character
        ("फ़ोलियो नंबर ", "folio", 8),  # and "फ़" as one
        ("खाता ", "account", 12),
        ("खाते में ", "account", 12),
        ("बैंक खाता ", "account", 12),
        ("बैंक ", "account", 12),
        ("khata ", "account", 12),
        ("khaata number ", "account", 12),
        ("khate me ", "account", 12),
        ("प्रान ", "account", 12),
        ("डीमैट ", "account", 16),
    ],
)
def test_bld_f119_a_number_beside_a_hindi_word_hides_in_either_kind_of_digits(
    before: str, kind: str, n: int
) -> None:
    for value in (digits(n), in_script(digits(n))):
        # The value is what the person typed, in their own digits: the vault, the mask and their words keep it.
        assert hidden(f"{before}{value} गलत है") == [(kind, value)]


@pytest.mark.parametrize(
    ("before", "kind", "n"),
    [
        ("Acc no ", "account", 12),
        ("Acc. ", "account", 12),
        ("accnt ", "account", 12),
        ("Folios ", "folio", 8),
    ],
)
def test_bld_f119_short_and_plural_english_words_count_too(before: str, kind: str, n: int) -> None:
    """Lane C's read: these were not hidden either. Two numbers after a plural are two details."""
    one, two = digits(n), digits(n)
    assert hidden(f"{before}{one} and {two} are late.") == [(kind, one), (kind, two)]


def test_bld_f119_a_birthdate_in_one_word_is_tagged_before_a_model_call() -> None:
    """A date of birth is no hidden kind (E-ENUMS.hidden), so people see it as before: the gateway tags it."""
    text = "The birthdate 04/09/1980 is wrong."
    assert [(m.pattern_id, text[m.start : m.end]) for m in scan(text)] == [("dob", "04/09/1980")]


def test_bld_f119_a_phone_in_hindi_digits_hides_with_no_word_beside_it() -> None:
    phone = in_script(digits(10, "6789"))
    assert hidden(f"{phone} पर फोन करें") == [("phone", phone)]
    assert detect.mask("phone", phone) == f"Phone ••••{phone[-2:]}"  # the last two as typed


def test_bld_f119_a_number_in_both_kinds_of_digits_is_one_find() -> None:
    """ "१9६471589०": read as typed, "471589" alone has the shape of a folio. Only the whole number is a detail."""
    for value in ("१9६471589०", "480468275670/0९"):
        assert [m.start for m in scan(f"फोलियो {value} अटका है")] == [7]
        assert hidden(f"फोलियो {value} अटका है") == [("folio", value)]
    assert hidden("Call 9876500012९ today") == [("phone", "9876500012")]  # only as typed is it a phone


def test_bld_f119_a_folio_with_its_slash_hides_whole() -> None:
    folio = f"{digits(7)}/89"
    assert hidden(f"फोलियो {folio} अटका है") == [("folio", folio)]
    assert hidden(f"Folio {in_script(folio)} is stuck") == [("folio", in_script(folio))]


def test_bld_f119_the_name_beside_such_a_number_hides_with_it() -> None:
    """Lane C's case: with the number not found, nothing else was hidden in the sentence, so the name stayed too."""
    folio = digits(8)
    assert hidden(f"फोलियो {folio} रवि शर्मा का है।") == [("folio", folio), ("name", "रवि शर्मा")]


def test_bld_f119_checksums_read_the_digits_in_any_script() -> None:
    rng = chance.rng
    for value, pattern in ((g.aadhaar(rng), "aadhaar"), (g.card(rng), "card")):
        assert pattern in {m.pattern_id for m in scan(f"फॉर्म में {in_script(value)} था")}
        # One digit changed: the check digit is still checked, so it is not that number.
        last = in_script(str((int(value[-1]) + 1) % 10))
        assert pattern not in {m.pattern_id for m in scan(f"फॉर्म में {in_script(value[:-1])}{last} था")}


def test_bld_f124_a_test_makes_up_the_same_numbers_in_every_run() -> None:
    assert (digits(8), digits(8)) == ("10018216", "18975417")


# ---- an account or a folio typed in groups of four ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("account <1234 5678 9012> is frozen", "account"),
        ("My Account: <1234-5678-9012> is frozen", "account"),
        ("a/c no. <1234 5678 901> was closed", "account"),
        ("The account number is <1234 5678 9012 34>", "account"),
        ("bank acc <1234 5678 9012 3456 78> bounced", "account"),
        ("खाता <१२३४ ५६७८ ९०१२> बंद है", "account"),
        ("खाता नंबर <1234 5678 9012> बंद है", "account"),
        ("khata <1234 5678 9012> band hai", "account"),
        ("folio <1234 5678> is stuck", "folio"),
        ("Folio no <1234-5678> is stuck", "folio"),
        ("folio: <1234 5678 901> is stuck", "folio"),
        ("Folio number <1234 5678/89> is stuck", "folio"),
        ("फोलियो <१२३४ ५६७८> अटका है", "folio"),
        # Beside something else, only the number itself.
        ("account <1234 5678 9012> 15-03-2026", "account"),
        ("account <1234 5678 9012> 15/03/2026 11:30", "account"),
        ("account <1234 5678 9012> 12:45", "account"),
        ("account <1234 5678 9012>, 5000 and 6000 rupees", "account"),
        ("folio <1234 5678>, 15-03-2026", "folio"),
        ("folio <1234 5678> 15-03-2026", "folio"),
    ],
)
def test_bld_f119_an_account_or_folio_typed_in_fours_is_one_number(text: str, kind: str) -> None:
    value = text[text.index("<") + 1 : text.index(">")]
    assert hidden(text.replace("<", "").replace(">", "")) == [(kind, value)]


@pytest.mark.parametrize("before", ["account 1234 5678 9012", "Folio 1234 5678"])
@pytest.mark.parametrize("between", [" ", ", ", " and "])
def test_bld_f119_a_phone_beside_one_typed_in_fours_is_its_own(before: str, between: str) -> None:
    kind, value = before.split(" ", 1)
    for gap in ("", " "):
        while True:
            phone = digits(5, "6789") + gap + digits(5)
            text = f"{before}{between}{phone} is wrong"
            # One run in ten of 13 digits or more passes a card's check digit, and hid whole before BLD-F119 too.
            if "card" not in {m.pattern_id for m in scan(text)}:
                break
        assert hidden(text) == [(kind.lower(), value), ("phone", phone)]


@pytest.mark.parametrize(
    "text",
    [
        "We get 5000-6000 folios a month",  # a range
        "1000-1500 folio updates come daily",
        "We charge per folio 5000-6000 rupees",
        "Folio 2023-2024 statements are late",  # years
        "In the folio 2024 5000 rows failed",
        "Account 2022 2023 2024 statements are missing",
        "Bank charged the account 5000 6000 7000 rupees",  # amounts
        "Bank branches 1001 1002 1003 are slow",  # a list
        "The last four of both accounts 1234 5678 9012",
        "Folios 1234 5678 2345 were the last four digits",
        "The account opened 15-03-2026 1130",  # a date and a time
        "account 2026-03-15 1130",
        "Bank account 15 03 2026 1130",
        "The bank list 1234 5678 9012",  # no word just before it
    ],
)
def test_bld_f119_two_numbers_are_not_joined(text: str) -> None:
    assert scan(text) == []


@pytest.mark.parametrize("word", ["account ", "folio ", "The SIP is ", "no "])
@pytest.mark.parametrize("group", ["2000", "1900", "5000", "2024"])
@pytest.mark.parametrize("gap", [" ", "-", ""])
@pytest.mark.parametrize("script", [str, in_script])
def test_bld_f119_a_long_run_of_years_or_amounts_is_read_at_once(
    word: str, group: str, gap: str, script: Callable[[str], str]
) -> None:
    """Lane A's review: 2000 is a year and a round hundred, and the check for both took twice as long for each more of
    them: 22 took over a second, and 40 would have taken days. Now 2,000 take a few milliseconds."""
    for groups in (24, 2_000):  # 24 first: a slow rule takes seconds here, and the run never hangs
        start = time.perf_counter()
        scan(script(word + (group + gap) * groups + "1"))
        assert time.perf_counter() - start < 1, groups


# ---- what stays as typed ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "वह रोज़ यहीं खाना खाता है",  # "खाता" (eats), and no number
        "खाता खोलने का फॉर्म बहुत लंबा है",
        "बैंक ने {six} रुपये लौटाए",  # an amount of six digits
        "बैठक 15/03/2026 को है",
        "बैठक १५/०३/२०२६ को है",
        "सिस्टम हर बार {ten} दिखाता है",  # "दिखाता" (shows) is not "खाता"
        "जन्माष्टमी 04/09/2026 को छुट्टी",  # the festival is not "जन्म" (birth)
        "जन्माष्टमी ०४/०९/२०२६ को छुट्टी",
    ],
)
def test_bld_f119_these_stay_as_typed(text: str) -> None:
    for six, ten in (
        (digits(6), digits(10, "12345")),
        (in_script(digits(6)), in_script(digits(10, "12345"))),
    ):
        assert scan(text.format(six=six, ten=ten)) == []
        assert hidden(text.format(six=six, ten=ten)) == []


# ---- it only ever finds more -----------------------------------------------------------------------------------


def test_bld_f119_r8s_rules_had_only_the_english_words() -> None:
    english = {p.id: p.words for p in r8_rules().patterns if p.words}
    assert english == {
        "bank_account": ("a/c", "a/c no", "account", "acct", "bank", "ac no"),
        "folio": ("folio", "folio no", "folio number"),
        "demat_16": ("demat", "dp", "dp id", "bo", "bo id", "client id"),
        "pran": ("pran",),
        "dob": ("dob", "d.o.b", "born", "birth", "birthday", "date of birth"),
    }


def test_bld_f119_nothing_found_before_is_lost() -> None:
    """On every shared vector, and with a Hindi digit or word put against a number, what r8's rules found is found
    today, alone or inside the whole number it was a piece of."""
    before = r8_rules()
    texts = [str(v["text"]) for v in build(n=5)["vectors"]]
    texts += [t.replace(" ", join) for t in texts[::7] for join in ("१", "खाता")]
    texts += [f"call {digits(10, '6789')}{in_script(str(i))} now" for i in range(10)]
    for text in texts:
        now = scan(text)
        for m in scan(text, rules=before):
            assert any(n.pattern_id == m.pattern_id and n.start <= m.start and m.end <= n.end for n in now), (
                text
            )


def _glued(rng: random.Random) -> str:
    """Runs, addresses and half addresses put against one another, some with 65 characters or more before an "@"."""
    pieces = [
        "a@b.com",
        "x.y@c.in",
        "_",
        "@",
        "a@b",
        ".",
        "-",
        "%40",
        " ",
        "1",
        "k" * 70,
        "z9" * 40,
        "_q" * 33,
        "é",
        "@d.co",
    ]
    return "".join(rng.choice(pieces) for _ in range(rng.randint(2, 9)))


def test_bld_f119_an_email_is_found_exactly_as_r8_found_it() -> None:
    """Only faster. A form that reads 64 characters at most before the "@" hid less in a long run against the end of
    another address (lane A's comparison)."""
    old = re.compile(R8_REGEX["email"])
    rng = chance.rng
    texts = [_glued(rng) for _ in range(4_000)] + ["a@b.com_" + "x" * 100 + "@d.com"]
    for text in texts:
        now = [(m.start, m.end) for m in scan(text) if m.pattern_id == "email"]
        assert now == [m.span() for m in old.finditer(text)], text


def test_bld_f119_the_tagger_reads_a_long_run_at_once() -> None:
    """It looks for addresses itself as well, and took the square of a run's length too: 2.8 s for 64,000 letters."""
    for piece in ("a", "IN0", "2000-", "a.", "a@"):
        start = time.perf_counter()
        tag_finds(piece * (64_000 // len(piece)) + "@", D, kfin_domains=[], people=False)
        assert time.perf_counter() - start < 1, piece


def test_bld_f119_the_tagger_finds_the_addresses_it_found() -> None:
    old = re.compile(R8_REGEX["email"])
    rng = chance.rng
    for text in (_glued(rng) for _ in range(1_000)):
        now = [
            (f.start, f.end) for f in tag_finds(text, D, kfin_domains=[], people=False) if f.type == "EMAIL"
        ]
        assert now == [m.span() for m in old.finditer(text)], text


def test_bld_f119_the_digit_table_is_one_for_one_and_covers_every_script() -> None:
    assert {ord(z) for z in _zeros()} == set(SCRIPT_ZEROS)
    for zero in SCRIPT_ZEROS:
        assert zero + 9 < 0x10000  # one UTF-16 unit, so the browser's positions are the same
        assert fold_digits(f"कॉल {in_script('0123456789', zero)} पर") == "कॉल 0123456789 पर"
    assert fold_digits("no digits, नहीं") == "no digits, नहीं"


def _zeros() -> list[str]:
    return [chr(code) for code, digit in load_rules().digits.items() if digit == "0"]


def test_bld_f119_a_hindi_full_stop_before_the_word_does_not_hide_it() -> None:
    account = digits(12)
    assert hidden(f"पैसा नहीं आया।खाता {account} है") == [("account", account)]


# ---- the log, and the pass over stored words ---------------------------------------------------------------------


def test_bld_f119_nn3_a_phone_in_hindi_digits_is_refused_in_a_log_line() -> None:
    assert value_patterns(in_script(digits(10, "6789"))) == ["mobile"]


def test_bld_f119_the_stored_words_pass_runs_once_more_for_these_rules() -> None:
    assert backfill.RULES == "r9.3"  # moved on by BLD-C281 and BLD-C271, one train (lane E, W-680)
    assert re.fullmatch(r"job:hide\.names_backfill:r9\.3", backfill.ENTITY)


# ---- "Hide it" and "Hide this": the same number in the other digits ------------------------------------------------


def _mixed(number: str) -> str:
    return number[:5] + in_script(number[5:])


WAYS: list[Callable[[str], str]] = [
    str,
    in_script,
    _mixed,
    lambda n: in_script(f"{n[:5]} {n[5:]}"),
    lambda n: f"{n[:5]}-{in_script(n[5:])}",
    lambda n: in_script(n, SCRIPT_ZEROS[1]),
]


@pytest.mark.parametrize("hid", WAYS)
@pytest.mark.parametrize("copy", WAYS)
def test_bld_f119_a_hidden_number_is_found_in_every_kind_of_digits(
    hid: Callable[[str], str], copy: Callable[[str], str]
) -> None:
    phone = digits(10, "6789")
    value, written = hid(phone), copy(phone)
    assert detect.same_value(value, written)
    for text in (f"फोन {written} पर करें", f"Call {written}, please", written):
        assert [text[s:e] for s, e in detect.value_places(text, value)] == [written]
        masked, n = detect.mask_in(text, value, "Phone ••••10")
        assert (masked, n) == (text.replace(written, "Phone ••••10"), 1)
    assert [f.value for f in detect.known_finds(f"फिर {written}", {value: ("phone", "reviewer")})] == [
        written
    ]


def test_bld_f119_a_short_number_or_a_folio_with_its_slash_is_the_same_one_too() -> None:
    for value in ("41255577/89", "45127", "AB12345"):
        other = in_script(value)
        assert detect.same_value(value, other) and detect.same_value(other, value)
        assert len(detect.value_places(f"क्रमांक {other} है", value)) == 1
        assert len(detect.value_places(f"क्रमांक {value} है", other)) == 1


def test_bld_f119_another_number_in_hindi_digits_is_not_this_one() -> None:
    phone = digits(10, "6789")
    for text in (
        in_script(f"1{phone}"),
        in_script(f"{phone}1"),
        in_script(f"1234 {phone[:4]} {phone[4:8]} {phone[8:]} 56"),  # a part of one written with gaps
        f"Phone ••••{in_script(phone[-2:])}",  # a mask's own last characters
    ):
        assert detect.value_places(text, phone) == [], text
        assert detect.value_places(fold_digits(text), phone) == [], text
    assert not detect.same_value(phone, in_script(phone[:-1]))


def test_bld_f119_what_was_found_as_typed_still_is() -> None:
    """Read as 0-9 it is a longer number. It hid before, so it still hides, as `scan` keeps it."""
    phone = digits(10, "6789")
    assert detect.value_places(f"{phone}{in_script('1')}", phone) == [(0, 10)]


def test_bld_f119_a_name_is_matched_as_before() -> None:
    assert detect.value_places("किरण और किरणों", "किरण") == [(0, 4)]
    assert detect.value_places("Kiran  Rao and Kiran Raona", "kiran rao") == [(0, 10)]
