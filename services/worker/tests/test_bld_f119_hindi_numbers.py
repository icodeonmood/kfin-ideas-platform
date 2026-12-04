"""BLD-F119, L-HIDE.detect, non-negotiables 2 and 4: a number written in Hindi is found like one in English, whether
the word beside it is Hindi ("फोलियो", "खाता", "khata") or the digits are ("९८७६…"). The shared vectors
(`pii/vectors.py`) hold both engines to every word and every script; these are the callers: what hides, what the masks
read, what the log refuses, and what must stay as typed. No database. Numbers are made up at run time."""

from __future__ import annotations

import random
import re
from dataclasses import replace

import generators as g
import pytest

from hide import backfill, detect
from pii.detect import Directory
from pii.log_rules import value_patterns
from pii.patterns import Rules, fold_digits, load_rules, scan
from pii.vectors import SCRIPT_ZEROS, build, in_script

D = Directory().compile()
ADDED_IN_ENGLISH_LETTERS = {
    "accounts", "accnt", "acc", "folios", "birthdate",
    "khata", "khaata", "khate", "khaate", "khaton", "khaaton", "foliyo", "dmat", "d-mat", "de-mat", "dimat",
    "janm", "janam", "janma", "janmdin", "janamdin", "janmtithi", "janamtithi", "paidaish",
}  # fmt: skip


def digits(n: int, first: str = "1") -> str:
    """`n` digits starting with 1, so never by chance an Aadhaar number or a phone as well."""
    return random.choice(first) + "".join(random.choice("0123456789") for _ in range(n - 1))


def r8_rules() -> Rules:
    """The rules as r8 had them: today's without the digits and the words in other scripts, and without the words
    added in English letters."""
    rules = load_rules()
    patterns = []
    for p in rules.patterns:
        kept = [
            i for i, word in enumerate(p.words) if word.isascii() and word not in ADDED_IN_ENGLISH_LETTERS
        ]
        patterns.append(
            replace(p, words=tuple(p.words[i] for i in kept), context=tuple(p.context[i] for i in kept))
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


def test_bld_f119_a_folio_with_its_slash_hides_whole() -> None:
    folio = f"{digits(7)}/89"
    assert hidden(f"फोलियो {folio} अटका है") == [("folio", folio)]
    assert hidden(f"Folio {in_script(folio)} is stuck") == [("folio", in_script(folio))]


def test_bld_f119_the_name_beside_such_a_number_hides_with_it() -> None:
    """Lane C's case: with the number not found, nothing else was hidden in the sentence, so the name stayed too."""
    folio = digits(8)
    assert hidden(f"फोलियो {folio} रवि शर्मा का है।") == [("folio", folio), ("name", "रवि शर्मा")]


def test_bld_f119_checksums_read_the_digits_in_any_script() -> None:
    rng = random.Random()
    for value, pattern in ((g.aadhaar(rng), "aadhaar"), (g.card(rng), "card")):
        assert pattern in {m.pattern_id for m in scan(f"फॉर्म में {in_script(value)} था")}
        # One digit changed: the check digit is still checked, so it is not that number.
        last = in_script(str((int(value[-1]) + 1) % 10))
        assert pattern not in {m.pattern_id for m in scan(f"फॉर्म में {in_script(value[:-1])}{last} था")}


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
    """On every shared vector, and with a Hindi digit or word put against a number, today's rules find at least the
    spans r8's did."""
    before = r8_rules()
    texts = [str(v["text"]) for v in build(n=5)["vectors"]]
    texts += [t.replace(" ", join) for t in texts[::7] for join in ("१", "खाता")]
    texts += [f"call {digits(10, '6789')}{in_script(str(i))} now" for i in range(10)]
    for text in texts:
        old = {(m.pattern_id, m.start, m.end) for m in scan(text, rules=before)}
        assert old <= {(m.pattern_id, m.start, m.end) for m in scan(text)}, text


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
    assert backfill.RULES == "r9"
    assert re.fullmatch(r"job:hide\.names_backfill:r9", backfill.ENTITY)
