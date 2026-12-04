"""Level-1 personal-data check (ARCHITECTURE §4.2 step 2) driven by `patterns.yaml`.

Results carry positions and labels, never the matched value, so they are safe to log and return.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

PATTERNS_FILE = Path(__file__).with_name("patterns.yaml")

Action = Literal["block", "warn"]
Span = tuple[int, int]

# Verhoeff tables (Aadhaar check digit).
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def verhoeff_valid(digits: str) -> bool:
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = _D[check][_P[i % 8][int(ch)]]
    return check == 0


def luhn_valid(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


@dataclass(frozen=True)
class Pattern:
    id: str
    label: str
    data_type: str
    regex: re.Pattern[str]
    action: Action
    checksum: str | None
    words: tuple[str, ...]  # the context words as the rules list them; `context` is what finds them
    context: re.Pattern[str] | None
    warn_if_kfin_domain: bool
    block_if_also: tuple[str, ...]
    log_ok: bool


@dataclass(frozen=True)
class Match:
    pattern_id: str
    label: str
    data_type: str
    start: int
    end: int
    action: Action


@dataclass(frozen=True)
class Rules:
    version: str
    window: int
    patterns: tuple[Pattern, ...]
    log_rules: dict[str, Any]
    digits: dict[int, str] = field(default_factory=dict)  # each digit of an Indian script -> its 0-9


def _script_words(words: list[str]) -> str:
    """Words in an Indian script as regex alternatives: with their accents as one character or as two, and with any
    joiner a keyboard puts between two letters, which shows as nothing (BLD-F119)."""
    forms = dict.fromkeys(
        f for w in words for f in (w, *(unicodedata.normalize(n, w) for n in ("NFC", "NFD")))
    )
    return "|".join("[\u200c\u200d]*".join(map(re.escape, form)) for form in forms)


def context_regex(
    words: Sequence[str], script_word_chars: str, script_words_not: list[str]
) -> re.Pattern[str]:
    """The context words as one regex: a plain ASCII word whole; a word in an Indian script at the start of a word, which
    may go on ("खाता" in "खाताधारक", not in "दिखाता"), unless the rules say that word is another one (BLD-F119). One and
    not one each: a text full of numbers asks for every number."""
    ascii_words = [w for w in words if w.isascii()]
    script = [w for w in words if not w.isascii()]
    parts = []
    if ascii_words:
        parts.append(rf"(?<![A-Za-z0-9])(?:{'|'.join(map(re.escape, ascii_words))})(?![A-Za-z0-9])")
    if script:
        parts.append(
            f"(?<![{script_word_chars}])(?!{_script_words(script_words_not)})(?:{_script_words(script)})"
        )
    return re.compile("|".join(parts), re.IGNORECASE)


def fold_digits(text: str, rules: Rules | None = None) -> str:
    """`text` with each digit of an Indian script as its 0-9 ("९८७६" as "9876"), one character for one, so a place in
    it is the same place in `text` (BLD-F119)."""
    return text if text.isascii() else text.translate((rules or load_rules()).digits)


@lru_cache(maxsize=1)
def word_char() -> str:
    """A character class for what continues a word at a value's edges: `\\w`, every combining mark (Unicode Mn, Mc
    and Me: the vowel signs and nasal marks of Devanagari and the other Indian scripts, and accents typed as marks)
    and the zero-width joiners those scripts use inside words. Python's `\\w` misses the marks, so "किरण" would
    otherwise match inside "किरणों" and leave "ों" after the mask (BLD-C066). The Basic Multilingual Plane holds
    every mark the Indian languages use."""
    ranges: list[tuple[int, int]] = []
    for cp in range(0x10000):
        if unicodedata.category(chr(cp)).startswith("M"):
            if ranges and ranges[-1][1] == cp - 1:
                ranges[-1] = (ranges[-1][0], cp)
            else:
                ranges.append((cp, cp))
    marks = "".join(f"\\u{a:04x}" if a == b else f"\\u{a:04x}-\\u{b:04x}" for a, b in ranges)
    return rf"[\w{marks}\u200c\u200d]"


@lru_cache(maxsize=1)
def load_rules(path: Path = PATTERNS_FILE) -> Rules:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    patterns = []
    script = str(raw["script_word_chars"]), list(raw["script_words_not"])
    for p in raw["patterns"]:
        flags = re.IGNORECASE if "i" in str(p.get("flags", "")) else 0
        patterns.append(
            Pattern(
                id=p["id"],
                label=p["label"],
                data_type=p["data_type"],
                regex=re.compile(p["regex"], flags),
                action=p["action"],
                checksum=p.get("checksum"),
                words=tuple(p.get("context", [])),
                context=context_regex(p["context"], *script) if p.get("context") else None,
                warn_if_kfin_domain=bool(p.get("warn_if_domain_in_env")),
                block_if_also=tuple(p.get("block_if_also", [])),
                log_ok=bool(p.get("log_ok", False)),
            )
        )
    return Rules(
        version=str(raw["version"]),
        window=int(raw["context_window_chars"]),
        patterns=tuple(patterns),
        log_rules=raw["log_rules"],
        digits={ord(zero) + i: str(i) for zero in raw["digit_zeros"] for i in range(10)},
    )


def _has_context(text: str, start: int, end: int, context: re.Pattern[str], window: int) -> bool:
    lo, hi = max(0, start - window), min(len(text), end + window)
    neighbourhood = text[lo:start] + " " + text[end:hi]
    return context.search(neighbourhood) is not None


def joined(spans: Sequence[Span]) -> dict[int, Span]:
    """Finds that run into each other, none covering the rest, hide as one: whoever reads them keeps one of two that
    overlap, and a piece of the other would show. Which find, by its place in `spans`, takes which whole run: the
    longest, then the first (BLD-F119)."""
    runs: list[tuple[int, int, list[int]]] = []
    for i in sorted(range(len(spans)), key=lambda i: spans[i]):
        start, end = spans[i]
        if runs and start < runs[-1][1]:
            lo, hi, run = runs.pop()
            run.append(i)
            runs.append((lo, max(hi, end), run))
        else:
            runs.append((start, end, [i]))
    out: dict[int, Span] = {}
    for lo, hi, run in runs:
        longest = max(run, key=lambda i: (spans[i][1] - spans[i][0], -i))
        if spans[longest] != (lo, hi):
            out[longest] = lo, hi
    return out


def scan(text: str, *, kfin_domains: list[str] | None = None, rules: Rules | None = None) -> list[Match]:
    """Every personal-data match in `text`, with the action that applies (block or warn). Positions are in `text` as
    typed. With digits of an Indian script in it, its copy in 0-9 is read, then the text as typed: a number only the
    second finds is kept ("9876500012" with a Hindi digit after it), a piece of one the first found is not (BLD-F119)."""
    r = rules or load_rules()
    domains = [d.lower() for d in (kfin_domains or [])]
    reads = tuple(dict.fromkeys((fold_digits(text, r), text)))
    found: list[Match] = []
    for p in r.patterns:
        whole: list[Span] = []  # what the read before found, in order
        for read in reads:
            spans: list[Span] = []
            at = 0
            for m in p.regex.finditer(read):
                if p.regex.groups and m.group(1) is None:
                    continue  # only the part that steps over a run quickly (the email pattern)
                value = m.group(0)
                digits = re.sub(r"[^0-9]", "", value)
                if p.checksum == "verhoeff" and not verhoeff_valid(digits):
                    continue
                if p.checksum == "luhn" and not (13 <= len(digits) <= 19 and luhn_valid(digits)):
                    continue
                if p.context and not _has_context(read, m.start(), m.end(), p.context, r.window):
                    continue
                while at < len(whole) and whole[at][1] < m.end():
                    at += 1
                if at < len(whole) and whole[at][0] <= m.start():
                    continue
                spans.append(m.span())
                action: Action = p.action
                if p.warn_if_kfin_domain and value.rsplit("@", 1)[-1].lower() in domains:
                    action = "warn"
                found.append(Match(p.id, p.label, p.data_type, m.start(), m.end(), action))
            whole = spans
    ids = {f.pattern_id for f in found}
    by_id = {p.id: p for p in r.patterns}
    own = [f.action == "block" and f.pattern_id != "dob" for f in found]
    found = [
        replace(f, action="block") if any(other in ids for other in by_id[f.pattern_id].block_if_also) else f
        for f in found
    ]
    # Joined among the kinds every mask hides, then among all that block, then among all: each reader takes one of these.
    for some in (
        [i for i, always in enumerate(own) if always],
        [i for i, f in enumerate(found) if f.action == "block"],
        list(range(len(found))),
    ):
        for k, (start, end) in joined([(found[i].start, found[i].end) for i in some]).items():
            found[some[k]] = replace(found[some[k]], start=start, end=end)
    return found


def blocks(text: str, *, kfin_domains: list[str] | None = None) -> bool:
    return any(m.action == "block" for m in scan(text, kfin_domains=kfin_domains))
