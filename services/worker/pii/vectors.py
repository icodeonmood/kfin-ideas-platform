"""Shared test vectors for the level-1 personal-data check (AT-B3-03, BLD-005).

Generated at run time from eval/golden/generators.py (never stored): every pattern in several variants, the
allowed forms (masked Aadhaar, KFin email warns only) and near misses that must not block; since BLD-F119 the same
for numbers in the digits of every Indian script and beside words in the Indian languages. Each vector carries
what it must do (`expect`) and exactly what the Python engine found (`python`), so the TypeScript engine is held
to the same answer, span for span.

python -m pii.vectors [--n 20]   prints the vectors as JSON
"""

from __future__ import annotations

import argparse
import importlib
import json
import random
import sys
from collections.abc import Callable
from typing import Any

from core.config import REPO_ROOT, get_settings
from pii.patterns import load_rules, scan

sys.path.insert(0, str(REPO_ROOT / "eval" / "golden")) if REPO_ROOT else None
g = importlib.import_module("generators")

Gen = Callable[[random.Random], str]


def _euin(rng: random.Random) -> str:
    return "E" + "".join(rng.choice("0123456789") for _ in range(6))


# (vector id, text template, generator, expected: (pattern ids any-of, action) or None for "no block, no warn")
CASES: list[tuple[str, str, Gen, tuple[tuple[str, ...], str] | None]] = [
    ("pan", "Investor PAN {v} called about a stuck redemption", g.pan, (("pan",), "block")),
    ("aadhaar", "The form had Aadhaar {v} written in the remarks box", g.aadhaar, (("aadhaar",), "block")),
    ("aadhaar_masked", "Aadhaar {v} is masked, which is allowed", g.aadhaar_masked, None),
    ("mobile", "Investor asked us to call back on {v} today", g.mobile, (("mobile",), "block")),
    ("email_external", "The distributor mailed {v} with the form", g.ext_email, (("email",), "block")),
    (
        "bank_account",
        "Redemption bounced because a/c {v} was closed",
        g.account,
        (("bank_account",), "block"),
    ),
    ("card", "Card {v} was declined at the counter", g.card, (("card",), "block")),
    ("folio", "Folio {v} has a stuck SIP", g.folio, (("folio",), "block")),
    ("demat", "Demat account {v} is frozen", g.demat, (("demat_in", "demat_16"), "block")),
    ("pran", "PRAN {v} was not updated in the CRA", g.pran, (("pran",), "block")),
    ("dob", "DOB {v} did not match the KYC record", g.dob, (("dob",), "block")),
    ("ifsc_alone", "The branch IFSC {v} changed after the merger", g.ifsc, (("ifsc",), "warn")),
    ("arn", "Distributor {v} asked for a commission statement", g.arn, (("arn",), "warn")),
    ("euin", "The EUIN {v} was missing on the form", _euin, (("euin",), "warn")),
]

# English words added with the Hindi ones (BLD-F119), each with every number in the text.
ENGLISH_CASES: list[tuple[str, str, Gen, str]] = [
    ("acc_no", "Acc no {v} was closed", g.account, "bank_account"),
    ("acc_dot", "Money went to Acc. {v} by mistake", g.account, "bank_account"),
    ("accnt", "The accnt {v} is frozen", g.account, "bank_account"),
    ("accounts", "Both accounts {v} and {w} were closed", g.account, "bank_account"),
    ("folios", "Folios {v} and {w} are late", g.folio, "folio"),
    ("birthdate", "The birthdate {v} does not match", g.dob, "dob"),
]

# An account or a folio typed in fours, straight after its word or "no" (BLD-F119); {d}: a date after it.
GROUP_CASES: list[tuple[str, str, int, str]] = [
    ("account", "The account {v} is frozen", 12, "bank_account"),
    ("account_no", "Bank a/c no. {v} bounced", 14, "bank_account"),
    ("account_date", "account {v} {d}", 12, "bank_account"),
    ("account_hindi", "खाता नंबर {v} बंद है", 16, "bank_account"),
    ("folio", "Folio {v} is stuck", 8, "folio"),
    ("folio_no", "Folio no: {v} {d}", 12, "folio"),
    ("folio_hindi", "फोलियो {v} अटका है", 11, "folio"),
]
# Two numbers or more that stay apart: ranges, years, amounts, lists, a date and a time.
GROUP_NEAR_MISSES = [
    "We get 5000-6000 folios a month",
    "We charge per folio 5000-6000 rupees",
    "Folio 2023-2024 statements are late",
    "Account 2022 2023 2024 statements are missing",
    "Bank charged the account 5000 6000 7000 rupees",
    "Bank branches 1001 1002 1003 are slow",
    "The account opened 15-03-2026 1130",
    "The bank list 1234 5678 9012",
]

# The zero of each script people type in India (Unicode): Hindi and Marathi, Bengali and Assamese, Punjabi, Gujarati,
# Odia, Tamil, Telugu, Kannada, Malayalam, Arabic, Urdu, Santali, Manipuri. Written out here, not read from the
# rules, so a script the rules leave out fails.
SCRIPT_ZEROS = (
    0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66, 0x0660, 0x06F0, 0x1C50, 0xABF0,
)  # fmt: skip


def in_script(text: str, zero: int = SCRIPT_ZEROS[0]) -> str:
    """`text` with its 0-9 written in the script's digits."""
    return text.translate({ord("0") + i: chr(zero + i) for i in range(10)})


def _mixed(rng: random.Random, text: str) -> str:
    """Some digits in Hindi, some in English, with at least one of each ("98७६५०००१२")."""
    at = [i for i, ch in enumerate(text) if ch.isdigit()]
    hindi = set(rng.sample(at, rng.randint(1, len(at) - 1)))
    return "".join(in_script(ch) if i in hindi else ch for i, ch in enumerate(text))


def _demat_16(rng: random.Random) -> str:
    return rng.choice("123456789") + "".join(rng.choice("0123456789") for _ in range(15))


def _phone(rng: random.Random) -> str:
    return rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(9))


# As people type them: the word in Hindi, in Marathi, or in Hindi with English letters. Found with the number in
# English digits and in Hindi digits (BLD-F119). "\u095e" is "फ़" as one character, "फ\u093c" as two.
HINDI_CASES: list[tuple[str, str, Gen, str]] = [
    ("folio", "फोलियो {v} में SIP अटकी है", g.folio, "folio"),
    ("folio_nukta", "फ\u093cोलियो नंबर {v} नहीं खुल रहा", g.folio, "folio"),
    ("folio_nukta_one", "\u095eोलियो नंबर {v} नहीं खुल रहा", g.folio, "folio"),
    ("folio_marathi", "फोलिओ क्रमांक {v} उघडत नाही", g.folio, "folio"),
    ("account", "पैसा खाता {v} में नहीं आया", g.account, "bank_account"),
    ("account_te", "खाते में {v} गलत लिखा है", g.account, "bank_account"),
    ("account_holder", "खाताधारक का नंबर {v} है", g.account, "bank_account"),
    ("account_danda", "पैसा नहीं आया।खाता {v} है", g.account, "bank_account"),
    ("account_marathi", "खात्यात {v} चुकीचा आहे", g.account, "bank_account"),
    ("bank", "बैंक ने {v} को बंद बताया", g.account, "bank_account"),
    ("bank_marathi", "बँकेने {v} बंद केले", g.account, "bank_account"),
    ("khata", "khata {v} me paisa nahi aaya", g.account, "bank_account"),
    ("khaata", "mera Khaata number {v} hai", g.account, "bank_account"),
    ("khate", "khate me {v} galat likha hai", g.account, "bank_account"),
    ("demat", "डीमैट {v} फ्रीज़ है", _demat_16, "demat_16"),
    ("pran", "प्रान {v} अपडेट नहीं हुआ", g.pran, "pran"),
    ("dob", "जन्म तिथि {v} मेल नहीं खाती", g.dob, "dob"),
    ("dob_day", "निवेशक का जन्मदिन {v} है", g.dob, "dob"),
    ("dob_janam", "janam tithi {v} galat hai", g.dob, "dob"),
    ("dob_joiner", "जन्\u200dम तिथि {v} मेल नहीं खाती", g.dob, "dob"),  # some keyboards put a joiner in "जन्म"
]
# A number in the language's own digits, beside the same English words as before, or with no word at all.
DIGIT_CASES: list[tuple[str, str, Gen, str]] = [
    ("mobile", "इस नंबर पर कॉल करें {v}", g.mobile, "mobile"),
    ("aadhaar", "फॉर्म में {v} लिखा था", g.aadhaar, "aadhaar"),
    ("card", "काउंटर पर {v} नहीं चला", g.card, "card"),
    ("pan", "निवेशक का {v} गलत है", g.pan, "pan"),
    ("folio", "Folio {v} has a stuck SIP", g.folio, "folio"),
    ("account", "Redemption bounced because a/c {v} was closed", g.account, "bank_account"),
]
BY_PATTERN: dict[str, Gen] = {
    "folio": g.folio,
    "bank_account": g.account,
    "demat_16": _demat_16,
    "pran": g.pran,
    "dob": g.dob,
}

# {n}: ten digits that are no phone; {s}: six digits; {d}: a full date; {hn}, {hs} and {hd}: the same in Hindi digits.
HINDI_NEAR_MISSES = [
    "वह रोज़ यहीं खाना खाता है",
    "खाता खोलने का फॉर्म बहुत लंबा है",
    "बैंक ने {s} रुपये लौटाए",
    "बैंक ने {hs} रुपये लौटाए",
    "बैंक ने ₹2,50,000 लौटाए",
    "बैठक 15/03/2026 को है",
    "बैठक १५/०३/२०२६ को है",
    "सिस्टम हर बार {n} दिखाता है",  # "दिखाता" (shows) ends in "खाता"
    "सिस्टम हर बार {hn} दिखाता है",
    "हमने पिछले साल {hn} यूनिट प्रोसेस कीं",
    "फॉर्म {s} बार वापस आया",
    "जन्माष्टमी {d} को छुट्टी",  # the festival, not a birth
    "जन्माष्टमी {hd} को छुट्टी",
    "जन्\u200dमाष्टमी {d} को छुट्टी",
    "{d} को जन्माष्टमी है",
]

NEAR_MISSES = [
    "We processed {n} units last year across all schemes",
    "Scheme code {s} and ISIN INF200K01RJ1 are fine",
    "The cut-off is 15/03/2026 for this quarter",
    "Invoice {s} from the vendor was paid late",
    "About {n} SIP registrations a month go NIGO",
    "Version 2.4.1 of the app shipped on 2026-11-02",
    "Both accounts teams met on 15/03/2026 about {s} cases",  # no birth word, and six digits are no account
    "All folios were checked, acc to the team",
]


def _long_email(rng: random.Random, local: int) -> str:
    """An address with `local` characters before the "@" and the longest domain there can be (253)."""
    letters = "abcdefghijklmnopqrstuvwxyz0123456789"
    before = "".join(rng.choice(letters + "._%+-") for _ in range(local - 1)) + "a"
    labels = ["".join(rng.choice(letters) for _ in range(61)) for _ in range(4)]
    return f"{before}@{'.'.join(labels)}.com"[: local + 1 + 253]


# Text made to be slow to read (BLD-F119): one piece many times over, after a start and before an end that does not
# fit. Every pattern reads each line, in both engines, against the clock.
SLOW_PIECES = (
    "0", "1", "9", "20", "2000", "2000 ", "2000-", "1900 ", "2024 ", "1234 ", "1234-", "98765 ", "+91 ", "91", "1 ",
    "1-", "1/", "12/", "1.", "1 Jan ", "2000-01-", "a", "a.", "a-", "A", "AB", "ABCDE1234", "IN", "IN0", "a@", "a@b.",
    "@", "%40", "#", "no ", "9876500012 \u0967 ", "9876500012\u0967 ", "\u0967", "\u0968\u0966\u0966\u0966 ", "खाता ", "क\u094d", "\u200d", "जन्म",
)  # fmt: skip
SLOW_STARTS = ("", "account ", "folio ", "The SIP is ", "no ", "a@", "खाता ", "+")
SLOW_ENDS = ("1", "x", "/")


def slow_lines() -> list[dict[str, Any]]:
    """Each line as its parts, in the order to read them: a few pieces first, so that a rule that doubles with each
    one fails there in seconds and never hangs; then 4,000 characters; then 64,000, for one that grows with the square
    of the length."""
    lines = [
        {"start": start, "piece": piece, "times": times, "end": end}
        for start in SLOW_STARTS
        for piece in SLOW_PIECES
        for end in SLOW_ENDS
        for times in (24, 4_000 // len(piece))
    ]
    lines += [{"start": "", "piece": p, "times": 64_000 // len(p), "end": "@"} for p in SLOW_PIECES]
    return lines


def _fours(number: str, gap: str) -> str:
    return gap.join(number[i : i + 4] for i in range(0, len(number), 4))


RUN_INTO: list[Gen] = [
    _phone, lambda rng: _fours(_demat_16(rng), " "), lambda rng: _phone(rng)[:5] + " " + _phone(rng)[:5], g.account, g.aadhaar,
    g.folio, g.pan, g.ifsc, g.dob, lambda rng: f"asha{rng.randint(10, 999)}@example.in",
    lambda rng: f"asha{rng.randint(10, 999)}@kfintech.com", lambda rng: f"ARN-{rng.randint(10_000, 999_999)}",
    lambda rng: str(rng.randint(1, 99_999)),
]  # fmt: skip


def run_into(rng: random.Random) -> str:
    """Two to four details typed with nothing or a space between them, each in English digits or an Indian script's: finds
    that run into each other, as in "६५३४६ 75248 57447" (BLD-F119)."""
    out = rng.choice(["", "", "account no ", "folio ", "खाता ", "born "])
    for _ in range(rng.randint(2, 4)):
        value = rng.choice(RUN_INTO)(rng)
        out += in_script(value, rng.choice(SCRIPT_ZEROS)) if rng.random() < 0.5 else value
        out += rng.choice(["", "", " ", "-"])
    return out


def build(n: int = 20, seed: int | None = None) -> dict[str, Any]:
    rng = g.default_rng(0) if seed is None else random.Random(seed)
    domains = get_settings().kfin_domains
    vectors: list[dict[str, Any]] = []

    def add(vid: str, text: str, expect: dict[str, Any]) -> None:
        found = scan(text, kfin_domains=domains)
        vectors.append(
            {
                "id": vid,
                "text": text,
                "expect": expect,
                "python": [
                    {"pattern": m.pattern_id, "action": m.action, "start": m.start, "end": m.end}
                    for m in found
                ],
            }
        )

    for vid, template, gen, expectation in CASES:
        for i in range(n):
            text = template.format(v=gen(rng))
            if expectation is None:
                add(f"{vid}-{i}", text, {"blocks": False, "warns": False, "patterns": []})
            else:
                patterns, action = expectation
                add(
                    f"{vid}-{i}",
                    text,
                    {"blocks": action == "block", "warns": action == "warn", "patterns": list(patterns)},
                )
    for i in range(n):
        kfin = g.kfin_email(rng, domains)
        add(
            f"email_kfin-{i}",
            f"Please write to {kfin} for the file",
            {"blocks": False, "warns": True, "patterns": ["email"]},
        )
        add(
            f"ifsc_with_account-{i}",
            f"Credit a/c {g.account(rng)} at IFSC {g.ifsc(rng)} for the refund",
            {"blocks": True, "warns": False, "patterns": ["bank_account", "ifsc"]},
        )
    for i, template in enumerate(NEAR_MISSES * max(1, n // len(NEAR_MISSES))):
        text = template.format(n=rng.randint(1_000_000_000, 5_999_999_999), s=rng.randint(100_000, 999_999))
        add(f"near_miss-{i}", text, {"blocks": False, "warns": False, "patterns": []})

    def blocked(vid: str, text: str, pattern: str) -> None:
        add(vid, text, {"blocks": True, "warns": False, "patterns": [pattern]})

    for vid, template, gen, pattern in ENGLISH_CASES:
        for i in range(n):
            values = [gen(rng) for _ in range(1 + template.count("{w}"))]
            blocked(f"english_{vid}-{i}", template.format(v=values[0], w=values[-1]), pattern)
    for vid, template, size, pattern in GROUP_CASES:
        for i in range(n):
            number = "1" + "".join(
                rng.choice("1234567") for _ in range(size - 1)
            )  # no year, no round hundred
            for how, gap in (("space", " "), ("hyphen", "-")):
                typed = _fours(number, gap)
                text = template.format(v=typed, d=g.dob(rng))
                blocked(f"fours_{vid}_{how}-{i}", text, pattern)
                blocked(f"fours_{vid}_{how}_digits-{i}", in_script(text), pattern)
    for i in range(n):
        for local in (1, 63, 64, 65, 200):  # 64 is the most a real address has before the "@"
            blocked(f"email_long_{local}-{i}", f"Mail {_long_email(rng, local)} about it", "email")
    for i, text in enumerate(GROUP_NEAR_MISSES):
        add(f"fours_near_miss-{i}", text, {"blocks": False, "warns": False, "patterns": []})
        add(f"fours_near_miss_digits-{i}", in_script(text), {"blocks": False, "warns": False, "patterns": []})
    for vid, template, gen, pattern in HINDI_CASES:
        for i in range(n):
            value = gen(rng)
            blocked(f"hindi_{vid}-{i}", template.format(v=value), pattern)
            blocked(f"hindi_{vid}_digits-{i}", template.format(v=in_script(value)), pattern)
            blocked(f"hindi_{vid}_mixed-{i}", template.format(v=_mixed(rng, value)), pattern)
    for vid, template, gen, pattern in DIGIT_CASES:
        for zero in SCRIPT_ZEROS:
            blocked(f"digits_{vid}-{zero:04x}", template.format(v=in_script(gen(rng), zero)), pattern)
        blocked(f"digits_{vid}-mixed", template.format(v=_mixed(rng, gen(rng))), pattern)
    # Every word the rules list in an Indian script, alone beside its number: both engines read each one.
    for p in load_rules().patterns:
        for word in p.words:
            if not word.isascii():
                blocked(f"word_{p.id}-{word}", f"{word} {BY_PATTERN[p.id](rng)}", p.id)
                at = rng.randint(1, len(word) - 1)
                joined = word[:at] + rng.choice("\u200c\u200d") + word[at:]
                blocked(f"word_joined_{p.id}-{word}", f"{joined} {BY_PATTERN[p.id](rng)}", p.id)
    # A number a Hindi digit follows was found before BLD-F119, when that digit was no digit to the rules.
    for i in range(n):
        blocked(f"digit_after-{i}", f"Call {_phone(rng)}{in_script(str(i % 10))} today", "mobile")
    for i, text in enumerate(("६५३४६ 75248 57447", "account no 6540 9511 5373 5600asha786@example.in")):
        blocked(f"run_into_known-{i}", text, "mobile" if i == 0 else "bank_account")
    for i in range(30 * n):
        text = run_into(rng)
        actions = {m.action for m in scan(text, kfin_domains=domains)}
        add(
            f"run_into-{i}",
            text,
            {"blocks": "block" in actions, "warns": actions == {"warn"}, "patterns": []},
        )
    for i, template in enumerate(HINDI_NEAR_MISSES * max(1, n // len(HINDI_NEAR_MISSES))):
        ten, six = str(rng.randint(1_000_000_000, 5_999_999_999)), str(rng.randint(100_000, 999_999))
        day = g.dob(rng)
        text = template.format(n=ten, s=six, d=day, hn=in_script(ten), hs=in_script(six), hd=in_script(day))
        add(f"hindi_near_miss-{i}", text, {"blocks": False, "warns": False, "patterns": []})
    return {"kfin_domains": domains, "count": len(vectors), "vectors": vectors, "slow": slow_lines()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=20)
    args = parser.parse_args(argv)
    json.dump(build(args.n), sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
