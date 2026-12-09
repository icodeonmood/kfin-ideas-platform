"""What to hide in a piece of text (L-HIDE.detect, DEC-103): patterns, then the gatekeeper, then names.

1. Values already hidden on this idea (a reviewer's "Hide this", an earlier gatekeeper find) are hidden again
   wherever they appear, so a value once hidden stays hidden in every new message and edit.
2. The shared pattern rules (`pii/patterns.yaml`): only `block` matches, mapped to a kind by `hide/config.yaml`,
   plus the patterns only hiding uses (UPI ids).
3. The gatekeeper, through the gateway (tagged first, non-negotiables 1 and 2), when the assistant is on: the
   customers it names (`investor_context_tags`) and its spans at or above `gatekeeper.personal_data_block`.
4. A person's name (Presidio and the KFin name recognisers), only in the same sentence as another hidden detail.
   Colleagues' names (the people directory) are never hidden.
5. What the person hid in their other texts on this idea ("carried", BLD-C265), and the names beside it that are a given
   name and a surname in our tables. Which values those are is `hide/core.py`'s `carried_values`.

A `Found` carries the value, so it is never logged; callers log counts and kinds only.
"""

from __future__ import annotations

import hashlib
import re
from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Container, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from functools import cache, lru_cache, partial
from pathlib import Path
from typing import Any

import yaml

from core.config import get_settings
from core.db import Conn
from core.logging import get_logger
from pii.patterns import fold_digits, joined, scan, word_char

log = get_logger("hide")
CONFIG_FILE = Path(__file__).with_name("config.yaml")
KINDS = ("folio", "pan", "phone", "email", "account", "aadhaar", "name")  # E-ENUMS.hidden (hidden_kind)
PRIORITY = {"reviewer": 0, "known": 0, "patterns": 1, "gatekeeper": 2, "names": 3}
MASK = "mask"  # a mask already in the text (`find`, `masked`): never stored, never returned
_MASK_TOKEN = re.compile(r"(?:Folio|PAN|Phone|Email|Account|Aadhaar|Name) ••••\S{0,2}")
CONTEXT_CHARS = 40
# The danda and double danda end a Hindi sentence (BLD-C247): without them a Hindi text is one sentence, and every
# name in it would hide beside a detail in any other.
_SENTENCE_END = re.compile(r"[.!?\u0964\u0965]+(?=\s|$)|\n")
# Widening the rules that find names, here or in `pii/detect.py`? Change `RULES` in `hide/backfill.py` too, or the texts
# already stored keep showing the names only the new rules find (BLD-C263).
# BLD-C256: the full stop after a title or an initial just before a name ("Dr. ", "डॉ. ", "A. K. ", "के. ") does not
# end the name's sentence. A one-letter word ("है.") counts too: that can only hide more, never less.
# BLD-C259: "Sh.", "Er.", "Adv.", "Km." and "स्व." too. "km." and "adv." can also mean kilometre and advance
# ("12 km. Ramesh Verma called"): the name then reaches back a sentence too far, which again only hides more.
_TITLES = "dr|mr|mrs|ms|mx|prof|shri|sri|smt|kum|capt|col|maj|lt|sh|er|adv|km"
_DEVA_TITLES = "डॉ|श्रीमती|सुश्री|श्री|कु|प्रो|स्व"
# One letter with its signs: a consonant or a vowel, the nukta, a vowel sign, then the nasal signs.
_DEVA_LETTER = "[\u0904-\u0939\u0958-\u0961\u0972-\u097f]\u093c?[\u093e-\u094c\u0955-\u0957\u0962\u0963]?[\u0900-\u0903]?"
# English letters said in Hindi in two letters (एम, आर); one-letter ones (ए, के) are _DEVA_LETTER.
_DEVA_LETTER_NAMES = "एफ|एच|एल|एम|एन|एस|आर|आई|वाई|क्यू|एक्स|डब्ल्यू|जेड|ज़ेड"
_INITIAL = f"(?:[A-Za-z]|{_DEVA_LETTER_NAMES}|{_DEVA_LETTER})"
# BLD-C291: what may stand just before a title or an initial. A space, a bracket or a quote, and also a mark that joins it
# to an email or another word with no space ("asha40@gmail.com/R. Subbulakshmi", "kr@x.in.P. Thangavel").
_LEAD_AFTER = "\\s(\"'\u201c\u2018)\\[\\]{}<>/\\\\|;:,=_.-"
# And a capital initial typed straight after an email's ending: "…gmail.comK. Venkatesh". Not after any small letter: the
# last capital of "PoA." or "MoU." is no initial (lane B). Both only ever hide more.
_RUN_IN = "(?:(?<=\\.[a-z]{2})|(?<=\\.[a-z]{3})|(?<=\\.[a-z]{4}))(?=[A-Z]\\.)"
_LEAD = re.compile(
    f"(?:(?:(?<![^{_LEAD_AFTER}])|{_RUN_IN})"
    f"(?:(?i:{_TITLES})|{_DEVA_TITLES}|{_INITIAL}(?:\\.{_INITIAL})*)\\.[ \u00a0]+)+$"
)
_LEAD_REACH = 80  # characters looked back from a name for its titles and initials


@dataclass(frozen=True)
class Found:
    start: int
    end: int
    kind: str
    value: str
    found_by: str = "patterns"  # hidden_details.found_by: patterns | gatekeeper | reviewer
    carried: bool = (
        False  # hidden here only because of what the person hid in another of their texts (BLD-C265)
    )


@dataclass(frozen=True)
class Config:
    from_patterns: dict[str, str]
    extra: tuple[tuple[str, re.Pattern[str]], ...]
    labels: dict[str, str]
    nouns: dict[str, str]
    articles: dict[str, str]
    gatekeeper_kinds: dict[str, str | None]


@lru_cache(maxsize=1)
def config(path: Path = CONFIG_FILE) -> Config:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    for section in ("labels", "nouns", "articles"):
        missing = set(KINDS) - set(raw[section])
        if missing:
            raise ValueError(f"hide config: {section} lacks {sorted(missing)}")
    kinds = list(raw["from_patterns"].values()) + [e["kind"] for e in raw.get("extra", [])]
    kinds += [k for k in raw["gatekeeper_kinds"].values() if k is not None]
    if not set(kinds) <= set(KINDS):
        raise ValueError("hide config: unknown hidden kind")
    return Config(
        from_patterns=dict(raw["from_patterns"]),
        extra=tuple((e["kind"], re.compile(e["regex"])) for e in raw.get("extra", [])),
        labels=dict(raw["labels"]),
        nouns=dict(raw["nouns"]),
        articles=dict(raw["articles"]),
        gatekeeper_kinds=dict(raw["gatekeeper_kinds"]),
    )


# ---- masks and words ---------------------------------------------------------------------------------------


MASK_TAIL_FROM = (
    5  # a value shorter than this shows no last characters, so a mask never gives most of it away
)


def mask(kind: str, value: str) -> str:
    """ "Folio ••••89": the kind's label, four dots and the value's last two characters (L-HIDE.rules/3). A value of
    fewer than five characters shows the label and the dots only (BLD-C069)."""
    compact = re.sub(r"\s", "", value)
    return f"{config().labels[kind]} ••••{compact[-2:] if len(compact) >= MASK_TAIL_FROM else ''}"


def mask_tokens(text: str) -> list[tuple[int, int]]:
    """Where masks already sit in a masked copy."""
    return list(_mask_spans(text))


@lru_cache(maxsize=4)
def _mask_spans(text: str) -> tuple[tuple[int, int], ...]:
    """`mask_tokens`, read once for a text that is searched for many values in a row (BLD-C278)."""
    return tuple((m.start(), m.end()) for m in _MASK_TOKEN.finditer(text))


def _masks_in(text: str) -> list[Found]:
    """The masks in a copy, each as a detail with no value (`found_by` MASK): a name, or any kind of number. Four dots
    typed against a value ("••••9876543210") are not one: more of the same number or word follows its last characters."""
    name = config().labels["name"]

    def goes_on(e: int) -> bool:
        last, after = text[e - 1], text[e : e + 1]
        if last.isdigit():
            return after.isdigit()
        return after != "" and not after.isdigit() and all(re.match(word_char(), ch) for ch in (last, after))

    return [
        Found(s, e, "name" if text.startswith(name, s) else "folio", "", MASK)
        for s, e in mask_tokens(text)
        if not goes_on(e)
    ]


def _clear_of(text: str, start: int, end: int, masks: list[Found]) -> list[tuple[int, int]]:
    """The pieces of a name's place outside the masks: the rules can read "Kiran Rao Phone ••••10" as one name. Not a piece
    with only the words people say beside a number ("Folio 12345678/89" is stored as "Folio Folio ••••89"), or with no
    letter and fewer than five digits ("4/7"): a longer number may be a customer's, after a mask someone typed."""
    from pii.detect import _ordinary

    pieces = [(start, end)]
    for m in masks:
        pieces = [(a, b) for s, e in pieces for a, b in ((s, min(e, m.start)), (max(s, m.end), e)) if a < b]
    if pieces == [(start, end)]:
        return pieces
    word, ordinary = _ordinary()
    trimmed = [
        (s + len(p) - len(p.lstrip()), e - len(p) + len(p.rstrip())) for s, e in pieces if (p := text[s:e])
    ]
    words = [(s, e, {w.casefold() for w in word.findall(text[s:e])} - ordinary) for s, e in trimmed]
    return [
        (s, e)
        for s, e, said in words
        if said and (any(ch.isalpha() for ch in text[s:e]) or sum(ch.isdigit() for ch in text[s:e]) > 4)
    ]


def noun(kind: str, *, article: bool = False) -> str:
    c = config()
    return f"{c.articles[kind]} {c.nouns[kind]}" if article else c.nouns[kind]


def kinds_line(kinds: Iterable[str]) -> str:
    """ "Folio number, PAN and phone number" for the draft panel's folded bar (C-HIDDEN.where), in first-seen order."""
    seen: list[str] = []
    for k in kinds:
        if k not in seen:
            seen.append(k)
    words = [noun(k) for k in seen]
    if not words:
        return ""
    line = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
    return line[0].upper() + line[1:]


def receipt(masks: list[str]) -> str | None:
    """ "Hid 3 personal details from everyone but you: Folio ••••89, PAN ••••4F, Phone ••••10." (C-HIDDEN.where)."""
    if not masks:
        return None
    n = len(masks)
    return f"Hid {n} personal detail{'' if n == 1 else 's'} from everyone but you: {', '.join(masks)}."


# ---- detection ---------------------------------------------------------------------------------------------


def pattern_finds(text: str) -> list[Found]:
    c = config()
    out: list[Found] = []
    for m in scan(text, kfin_domains=get_settings().kfin_domains):
        kind = c.from_patterns.get(m.pattern_id)
        if kind and m.action == "block":
            out.append(Found(m.start, m.end, kind, text[m.start : m.end]))
    for kind, rx in c.extra:
        out.extend(Found(m.start(), m.end(), kind, m.group(0)) for m in rx.finditer(text))
    for i, (start, end) in joined([(f.start, f.end) for f in out]).items():  # a UPI id too
        out[i] = Found(start, end, out[i].kind, text[start:end])
    return out


def classify(value: str, text: str | None = None, start: int | None = None) -> str:
    """The kind for words someone selected to hide: the pattern that covers most of them, read with the words around
    them when given (a folio number needs "folio" nearby), else Name."""
    if text is None or start is None:
        text, start = value, 0
    lo = max(0, start - CONTEXT_CHARS)
    window = text[lo : start + len(value) + CONTEXT_CHARS]
    s, e = start - lo, start - lo + len(value)
    best, cover = "name", 0
    for f in pattern_finds(window):
        overlap = min(e, f.end) - max(s, f.start)
        if overlap > cover:
            best, cover = f.kind, overlap
    return best if cover * 2 >= len(value.strip()) else "name"


def occurrences(text: str, value: str) -> list[tuple[int, int]]:
    """Exact, case-sensitive places of `value` (mapping a selection back to the words it came from)."""
    out: list[tuple[int, int]] = []
    if not value:
        return out
    at = text.find(value)
    while at != -1:
        out.append((at, at + len(value)))
        at = text.find(value, at + len(value))
    return out


_LONG_NUMBER = re.compile(r"(\+?)([0-9]+)(/[0-9]{1,2})?")
LONG_FROM = 8  # digits


def _long_number(value: str) -> str | None:
    """A number of eight digits or more (a phone, an account, a folio with its "/89") without its spaces and hyphens;
    None for anything else."""
    bare = re.sub(r"[\s-]", "", value)
    if _LONG_NUMBER.fullmatch(bare) is None or sum(ch.isdigit() for ch in bare) < LONG_FROM:
        return None
    return bare


@lru_cache(maxsize=256)
def value_pattern(value: str) -> re.Pattern[str] | None:
    """`value` as whole words, any case, any run of spaces between its words: "kiran  rao" matches "Kiran Rao",
    "Rao" does not match inside "Raona", and "किरण" does not match inside "किरणों" (`word_char`, BLD-C066). A long
    number is the same number with any spaces or hyphens between any two of its characters, the "+" and the "/"
    included, and against a letter ("no9876543210"), as the pattern rules and the vault read it; never inside a longer
    number. A value always matches itself, however it was typed (BLD-C264)."""
    words = value.split()
    if not words:
        return None
    number = _long_number(value)
    if number is not None:
        return re.compile(rf"(?<![0-9]){r'[\s-]*'.join(map(re.escape, number))}(?![0-9])")
    body = r"\s+".join(re.escape(w) for w in words)
    w = word_char()
    return re.compile(rf"(?<!{w}){body}(?!{w})", re.IGNORECASE)


# What joins the groups of one number: spaces and hyphens. A new line or a tab ends it: a numbered list, a pasted column.
_GAP = r"(?:-|[^\S\t\n\r\f\v])"
# A card or an ID in groups of four.
_IN_FOURS = re.compile(rf"(?<![0-9])[0-9]{{4}}(?:{_GAP}{{1,3}}[0-9]{{4}}){{2,}}(?![0-9])")
_DIGIT_BEFORE, _DIGIT_AFTER = re.compile(rf"[0-9]{_GAP}+\Z"), re.compile(rf"{_GAP}+[0-9]")


def _in_a_longer_one(text: str, start: int, end: int, value: str, masks: list[tuple[int, int]]) -> bool:
    """A long number found with other gaps than its own is only a part of another number when there are digits on both
    sides of it, over a gap ("1234 9876 5432 10"), or when it is some of the groups of a number written in fours. Typed
    as it was hidden, or without a gap, it is the number. The digits a mask ends with are not a number's."""
    written = text[start:end]
    if written == _long_number(value) or written.split() == value.strip().strip("-").split():
        return False
    before, after = _DIGIT_BEFORE.search(text[:start]), _DIGIT_AFTER.match(text[end:])
    if before and after and not any(a <= before.start() < b for a, b in masks):
        return True
    return any(
        m.start() <= start and end <= m.end() and m.span() != (start, end) for m in _IN_FOURS.finditer(text)
    )


def value_places(text: str, value: str, *, skip_masks: bool = True) -> list[tuple[int, int]]:
    """Where `value` appears in `text` as whole words, in any case, outside the masks already there. A long number is
    not found in a part of a longer one written with gaps. A number is the same one in the digits of any Indian script:
    both are read as 0-9, then as typed, as `scan` reads a text (BLD-F119)."""
    places: list[tuple[int, int]] = []
    for t, v in dict.fromkeys(((fold_digits(text), fold_digits(value)), (text, value))):
        places += [
            (s, e)
            for s, e in _places(t, v, skip_masks=skip_masks)
            if all(e <= a or s >= b for a, b in places)
        ]
    return sorted(places)


@lru_cache(maxsize=1)
def _word_at() -> Callable[[str, int], re.Match[str] | None]:
    """Whether a word goes on at a place in a text: `word_char`, built once."""
    return re.compile(word_char(), re.IGNORECASE).match


@lru_cache(maxsize=4096)
def _body(value: str) -> re.Pattern[str] | None:
    """`value_pattern` without the look at the characters on either side of a word, for `_places`, which looks at them
    itself (`_matches`). Each pattern held the class of every mark of the Indian scripts, and building it took nearly all the
    time a long sheet saved again took to read (BLD-C278). A long number keeps its own pattern, whose edges are digits."""
    words = value.split()
    if not words or _long_number(value) is not None:
        return value_pattern(value)
    return re.compile(r"\s+".join(re.escape(w) for w in words), re.IGNORECASE)


def _matches(rx: re.Pattern[str], text: str, *, edges: bool) -> Iterator[tuple[int, int]]:
    """The places `rx.finditer` gives, and with `edges`, only those with no word going on before or after them, as
    `value_pattern`'s look on either side gives them: a place with a word beside it is passed over, and the search goes on
    from its next character."""
    if not edges:
        yield from (m.span() for m in rx.finditer(text))
        return
    word_at, at = _word_at(), 0
    while (m := rx.search(text, at)) is not None:
        start, end = m.span()
        if (start and word_at(text, start - 1)) or word_at(text, end):
            at = start + 1
            continue
        yield start, end
        at = end


def _places(text: str, value: str, *, skip_masks: bool) -> list[tuple[int, int]]:
    rx = _body(value)
    if rx is None or not text:
        return []
    tokens = mask_tokens(text)
    masks = tokens if skip_masks else []
    long = _long_number(value) is not None
    return [
        (s, e)
        for s, e in _matches(rx, text, edges=not long)
        if all(e <= a or s >= b for a, b in masks)
        and not (long and _in_a_longer_one(text, s, e, value, tokens))
    ]


# `re.IGNORECASE` takes "\u0130" and "\u0131" for an "i", and `casefold` does not. They agree on every other character.
_ANY_I = {0x130: "i", 0x131: "i"}


def plain(text: str) -> str:
    """`text` in one case, with one space between its words and its digits as 0-9."""
    return " ".join(fold_digits(text).translate(_ANY_I).casefold().split())


def quick_look(text: str) -> Callable[[str], bool]:
    """For a long text and many values: whether a value may be in `text`, at the price of one plain search. True for every one
    that `value_places` finds, and for a few that it does not (a part of a word, a place inside a mask). `text` is made ready
    once: its digits as 0-9, then in one case with one space between its words, and without spaces and hyphens for a long
    number, which is typed with any (BLD-B296)."""
    digits = fold_digits(text)
    bare = re.sub(r"[\s-]+", "", digits)
    words = plain(digits)

    def may_be(value: str) -> bool:
        value = fold_digits(value)
        number = _long_number(value)
        if number is not None:
            return number in bare
        look_for = plain(value)
        return look_for != "" and look_for in words

    return may_be


def same_value(a: str, b: str) -> bool:
    """The same value, whatever its gaps and case, and whichever script its digits are in (BLD-F119)."""
    a, b = fold_digits(a), fold_digits(b)
    number = _long_number(a)
    if number is not None:
        return number == _long_number(b)
    rx = value_pattern(a)
    return rx is not None and rx.fullmatch(b) is not None


def mask_in(text: str, value: str, masked: str | None = None, kind: str = "name") -> tuple[str, int]:
    """`text` with every whole-word, any-case place of `value` replaced by its mask; and how many were replaced.
    Each place is masked from its own characters unless `masked` is given."""
    places = value_places(text, value)
    out = text
    for s, e in reversed(places):
        out = out[:s] + (masked if masked is not None else mask(kind, text[s:e])) + out[e:]
    return out, len(places)


def known_finds(text: str, known: Mapping[str, tuple[str, str]]) -> list[Found]:
    """Every place a value already hidden on this idea appears again, as whole words in any case. `known`: value ->
    (kind, found_by). Each find carries the characters as written there. The text is read once, and each value looked for
    only where it can start (`_Words`): a sheet saved again holds every name and number of its first save (BLD-C289)."""
    if not known:
        return []
    words = _Words(text)
    out: list[Found] = []
    for value, (kind, found_by) in known.items():
        out.extend(Found(s, e, kind, text[s:e], found_by) for s, e in words.places(value))
    return out


# ---- what a person hid in their other texts on the idea (BLD-C265) ------------------------------------------


def _table_words(value: str) -> tuple[tuple[list[tuple[int, int, str]], frozenset[str], frozenset[str]], ...]:
    """The Latin and the Devanagari words of `value`, each with the given names and the surnames we know in its script."""
    from pii.detect import _deva_lexicon, _deva_tokens, _latin_words, _lexicon

    return (_latin_words(value), *_lexicon()), (_deva_tokens(value), *_deva_lexicon())


def in_name_tables(value: str) -> bool:
    """A given name and a surname in our tables, first and last, in either order, in Latin letters or Devanagari. The
    rules also take reason codes, fund houses and branches for names ("R07", "Groww", "Vizag branch"), so a name they
    found is carried into the person's other texts only when it passes this."""
    for tokens, given, surnames in _table_words(value):
        if len(tokens) < 2:
            continue
        first, last = tokens[0][2], tokens[-1][2]
        if (first in given and last in surnames) or (first in surnames and last in given):
            return True
    return False


def _known_part(f: Found) -> list[Found]:
    """`f`, when our tables know the words at its ends (`in_name_tables`). Otherwise what lies between the first and the last
    word that have a surname for a given name in it, or the other way round: "Siddiqi Priya Verma" of "A Siddiqi Priya
    Verma". The more names the tables know, the longer the one the rules find, and "Priya Verma" in it must not be lost
    (BLD-C274)."""
    if in_name_tables(f.value):
        return [f]
    out: list[Found] = []
    for tokens, given, surnames in _table_words(f.value):
        first = [i for i, w in enumerate(tokens) if w[2] in given]
        last = [i for i, w in enumerate(tokens) if w[2] in surnames]
        ends = [i for i in first if set(last) - {i}] + [i for i in last if set(first) - {i}]
        if ends:
            s, e = tokens[min(ends)][0], tokens[max(ends)][1]
            out.append(replace(f, start=f.start + s, end=f.start + e, value=f.value[s:e]))
    return out


def _full_names(text: str) -> list[tuple[int, int]]:
    """The places of the given names with their surnames that our tables know."""
    from pii.detect import _devanagari_people, _name_pairs

    hindi = [(s, e) for s, e, _ in _devanagari_people(text) if in_name_tables(text[s:e])]
    return sorted({*_name_pairs(text), *_name_pairs(text, core=True), *hindi})


def _names_in_a_row(text: str) -> list[str]:
    """Customers can be typed one after another with no comma, and the next text says one of them alone. So every name of
    two to four words side by side: first names and a last name, or a last name and first names ("Mehta Abhinav" of "Salma
    Kamaldeep Mehta Abhinav Anupam Shah", BLD-C274, lane F). Two people can give one ("Joshi Asha" of "Sunita Joshi Asha"):
    better that than a customer left out. Not a piece of a name the first tables knew ("Ravi Kumar" of "Ravi Kumar Sharma",
    mostly somebody else)."""
    from pii.detect import _latin_words, _lexicon, _name_pairs, _spaced

    given, surnames = _lexicon()
    words = _latin_words(text)
    known = iter([*_name_pairs(text, core=True), (len(text), len(text))])
    s, e = next(known)
    out: list[str] = []
    for i, (start, _, first) in enumerate(words):
        while e <= start:
            s, e = next(known)
        for before, word in zip(words[i : i + 3], words[i + 1 : i + 4], strict=False):
            if not _spaced(text, before, word):
                break
            whole = (first in given and word[2] in surnames) or (first in surnames and word[2] in given)
            if whole and not (s <= start and word[1] <= e):
                out.append(text[start : word[1]])
            if word[2] not in given:
                break
    return out


def _tails(value: str) -> list[str]:
    """The words after the last given name of a name, when they are two or more, with only spaces between them, and the last
    is a surname we know: "Kumar Sharma" of "Ravi Kumar Sharma", "Devi Joshi" of "Sunita Devi Joshi". Our tables don't hold
    "Kumar" or "Devi" as a given name, so to them it is no full name, and a text that says it alone is the same customer
    (BLD-C269, part 2, item 175; lane E's W-736). From the last given name, so that a value that holds two people gives the
    second one's ("Kumar Sharma" of "Sunita Joshi Asha Ravi Kumar Sharma"), never words of both ("Verma / Sunita Joshi");
    where the words after it hold a given name, the name from that one on is `names_in`'s already ("Mohan Sharma"). One word
    alone is not looked for: "Joshi" of "Ms Sunita Joshi" stands in colleagues' and clients' names (lane A's T1)."""
    from pii.detect import _spaced

    out: list[str] = []
    for tokens, given, surnames in _table_words(value):
        last = max((i for i, (_, _, w) in enumerate(tokens) if w in given), default=len(tokens))
        tail = tokens[last + 1 :]
        if len(tail) > 1 and tail[-1][2] in surnames and all(map(partial(_spaced, value), tail, tail[1:])):
            out.append(value[tail[0][0] : tail[-1][1]])
    return out


def names_in(value: str, shown: Iterable[str] = ()) -> list[str]:
    """The full names inside a longer one the rules found. The name model reads "Jaipur Sunita Joshi 62…21" as one name, and
    the idea's other texts say "Sunita Joshi" (BLD-C272). They are looked for there beside the value itself, never "Jaipur"
    or a first name alone. "Asha Farhan Qureshi" can be two people, so the name from its last given name on is looked for as
    well. So is the name the first tables read in it, which was the value before the others made it longer (BLD-C274), and the
    words after its last given name, when they are two or more (`_tails`, BLD-C269). Not a name inside one of `shown`, what the
    person shows: that one would be hidden in part."""
    from pii.detect import _lexicon_people, _name_pairs, _stop_words

    places = {*_full_names(value)}
    whole = _name_pairs(value, core=True)
    for start, end, _ in _lexicon_people(value, _stop_words(), core=True):
        cut = [(s, e) for s, e in whole if s < start < e or s < end < e]  # they read four words at most
        start, end = min([start, *(s for s, _ in cut)]), max([end, *(e for _, e in cut)])
        if value[start:end] != value.strip() and in_name_tables(value[start:end]):
            places.add((start, end))
    names: list[str] = []
    for s, e in sorted(places):
        name = value[s:e]
        given_at = (at for said, given, _ in _table_words(name) for at, _, w in said[:-1] if w in given)
        last = name[max(given_at, default=0) :]
        names += [name, last] if in_name_tables(last) else [name]
    names += _names_in_a_row(value) + _tails(value)
    keep = [(k, k.casefold()) for k in shown]
    return [
        n
        for n in dict.fromkeys(names)
        if n != value.strip()
        # a sheet can hold thousands of names: most are ruled out before a pattern is built
        and not any(n.split()[0].casefold() in folded and value_places(k, n) for k, folded in keep)
    ]


def carried_finds(text: str, carried: Mapping[str, tuple[str, str]]) -> list[Found]:
    """Every place of a carried value, as whole words in any case. One exception: a name of one word hidden with a capital
    ("Asha") is found only where it has one, because the same word in lower case can be an ordinary one ("mujhe asha
    hai"). `carried`: value -> (kind, found_by), a one-word name written as it was hidden."""
    may_be = quick_look(text)  # a file can carry hundreds of names
    out: list[Found] = []
    for value, (kind, found_by) in carried.items():
        if not may_be(value):
            continue
        words = value.split()
        capital = kind == "name" and len(words) == 1 and words[0][0].isupper()
        out.extend(
            Found(s, e, kind, text[s:e], found_by, carried=True)
            for s, e in value_places(text, value)
            if not capital or text[s].isupper()
        )
    return out


# The halves of two words typed as one. Not at a full stop: the "pdf" of a file's name is no name.
_HALF = re.compile(r"[^\s,;:/&+_-]{2,}")


def _left_words(f: Found, over: list[Found]) -> list[Found]:
    """What is left of a carried name beside the finds in `over`: its words, each a find of its own, and of a word that runs
    into one, the other half ("Thimqa" of "Thimqa-Priyanka"). Not an everyday half: it would be hidden in the whole text."""
    from pii.detect import _ordinary

    _, ordinary = _ordinary()

    def clear(m: re.Match[str]) -> bool:
        return all(f.start + m.end() <= c.start or f.start + m.start() >= c.end for c in over)

    left: list[re.Match[str]] = []
    for word in re.finditer(r"\S+", f.value):
        halves = _HALF.finditer(f.value, word.start(), word.end())
        left += (
            [word]
            if clear(word)
            else [h for h in halves if clear(h) and h.group().casefold() not in ordinary]
        )
    return [
        Found(f.start + m.start(), f.start + m.end(), "name", m.group(), f.found_by, carried=True)
        for m in left
    ]


def _with_carried(
    text: str,
    chosen: list[Found],
    places: list[Found],
    people: Callable[[], list[tuple[int, int]]],
    apart: Callable[[list[Found]], list[Found]] = list,
) -> list[Found]:
    """`chosen` (what is found without carrying) and the carried places. A place found anyway stays as it was found. One
    the rules found a piece of ("Kiran" of "Kiran raxqzv") is hidden whole, and counts as found here. Where the assistant or
    the desk found a piece, theirs stays and the rest is hidden beside it, a name word by word. `apart`: what `find` leaves
    out of a colleague's or a client's name, for the names each round looks for again."""
    from pii.detect import meeting

    grown: set[Found] = set()  # they can reach into the next sentence, and to the name in it
    searched = {f.value for f in places}
    again: set[str] = set()  # looked for because the rules found it beside a carried name
    while places:
        rest: list[Found] = []
        met: list[Found] = []
        whole: list[Found] = []
        pieces: set[Found] = set()
        run_into = meeting(chosen)  # no place meets another, so what one takes is not there for the next
        for f in non_overlapping(places):
            over = run_into(f.start, f.end)
            inside = all(f.start <= c.start and c.end <= f.end and c.found_by == "patterns" for c in over)
            if inside and len(over) > 1 and f.value in again and not _parts(f, over, person=True):
                # Hidden already, as the names it is made of. They stay so: the next text can say one of them alone.
                met.append(f)
            elif inside and all((c.start, c.end) != (f.start, f.end) for c in over):
                pieces.update(over)
                whole.append(replace(f, carried=not over))
                grown |= {replace(f, carried=False)} if over else set()
            elif f.kind == "name":
                rest += _left_words(f, over)
                # Where the rules found it, or a name it runs into, it hides the names beside it all the same. The more names
                # our tables know, the more of them the rules find by themselves (BLD-C274, lane F).
                if any(c.kind == "name" and c.found_by == "patterns" for c in over):
                    met.append(f)
            else:
                rest += _parts(f, over)
        chosen = non_overlapping([c for c in chosen if c not in pieces] + whole + rest)
        added = [f for f in chosen if f.carried or f in grown] + met
        # A folio or a phone is a detail whoever found it, and hides the names in its sentence. A carried name hides only
        # another name in our tables: the rules would also take "Groww" beside it, which is readable today.
        near = _outside(text, names_near(text, people(), [f for f in added if f.kind != "name"]), chosen)
        known = [part for f in names_near(text, people(), added) for part in _known_part(f)]
        near = list(dict.fromkeys([*near, *_outside(text, known, chosen)]))
        chosen = non_overlapping(chosen + [replace(f, carried=True) for f in near])
        # The next save finds these names in every sentence, because this text then has a detail for each: so does this one.
        # The names inside a longer one too, as for the next text (`names_in`). And those beside a carried name that the rules
        # found by themselves, each once.
        values = {f.value: (f.kind, f.found_by) for f in near + rest}
        beside = [f for f in known if f.value not in searched]
        searched |= {f.value for f in known}
        again = {n for f in beside for n in (f.value, *names_in(f.value))} - values.keys()
        values |= {f.value: (f.kind, f.found_by) for f in beside}
        places = apart(
            carried_finds(
                text, {n: (f.kind, f.found_by) for f in near + beside for n in names_in(f.value)} | values
            )
        )
    return sorted(chosen, key=lambda f: f.start)


@lru_cache(maxsize=1)
def _words() -> re.Pattern[str]:
    return re.compile(f"{word_char()}+")


_NO_GAP = re.compile(r"[^\s-]+")  # what `value_pattern` allows no gap inside: a long number's characters


class _Read:
    """A text read once, as typed or with its digits as 0-9 (`fold_digits`, BLD-F119), so that each value is looked for
    only where it can start: a value that starts with a word where a word of the same `plain` form stands, and a long number
    where its characters stand with the gaps between them taken out, as `value_pattern` allows any (BLD-C289). The places
    are `_places`', which searched the whole text for each value: a sheet of 5,000 rows, a name and a phone in each, took
    16 s to read again, the phones 12 s of it."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.at: dict[str, list[int]] = {}
        for m in _words().finditer(text):
            self.at.setdefault(plain(m.group()), []).append(m.start())
        self.masks = list(_mask_spans(text))
        self.mask_starts = [s for s, _ in self.masks]
        self._bare: tuple[str, array[int]] | None = None

    def _numbers(self, number: str) -> list[int]:
        """Where `number` starts, read with no gaps."""
        if self._bare is None:
            chars, at = [], array("q")
            for m in _NO_GAP.finditer(self.text):
                chars.append(m.group())
                at.extend(range(m.start(), m.end()))
            self._bare = "".join(chars), at
        bare, at = self._bare
        out, i = [], bare.find(number)
        while i >= 0:
            out.append(at[i])
            i = bare.find(number, i + 1)
        return out

    def places(self, value: str) -> list[tuple[int, int]]:
        """`_places(text, value, skip_masks=True)`. As `_matches` does, the search goes on from the end of each place it
        takes, also one a mask then leaves out. A value is matched only where it can start, so that a short text on an idea
        that hides a whole sheet builds no pattern for the values it cannot hold (`_body` keeps 4,096)."""
        if not self.text:
            return []
        number = _long_number(value)
        if number is not None:
            starts = self._numbers(number)
        elif (first := _words().match(value)) is not None:
            starts = self.at.get(plain(first.group()), [])
        else:  # it starts with no word ("(Asha)"): searched for over the whole text, as before
            return _places(self.text, value, skip_masks=True)
        rx = _body(value) if starts else None
        if rx is None:
            return []
        word_at, out, end = _word_at(), [], 0
        for s in starts:
            if s < end:
                continue
            m = rx.match(self.text, s)
            if m is None or (number is None and word_at(self.text, m.end())):
                continue  # a word goes on after it: passed over, as `_matches` does
            end = m.end()
            i = bisect_left(self.mask_starts, end) - 1
            if i >= 0 and self.masks[i][1] > s:
                continue
            if number is not None and _in_a_longer_one(self.text, s, end, value, self.masks):
                continue
            out.append((s, end))
        return out


class _Words:
    """The words of a text, each as `plain` reads it, with where it starts. A sheet of customers holds thousands of names,
    most of them once: how often each word comes tells which name may come again, and a name is looked for only where its
    first word stands. Searching the whole sheet for each name took minutes (BLD-C269). The next save looks for every value
    the idea hides in the same way, numbers too (`known_finds`, BLD-C289)."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.typed = _Read(text)
        self.at = self.typed.at
        folded = fold_digits(text)  # once: a text in an Indian script is read again whole to fold its digits
        self._folded_text = text if folded == text else folded
        self._folded: _Read | None = None

    def of(self, value: str) -> list[str]:
        return [plain(w) for w in _words().findall(value)]

    def again(self, value: str) -> bool:
        """Whether `value` may stand in the text twice or more: each of its words does."""
        words = self.of(value)
        return bool(words) and all(len(self.at.get(w, ())) > 1 for w in words)

    def _read(self, text: str) -> _Read:
        if text is self.text:
            return self.typed
        if self._folded is None:
            self._folded = _Read(text)
        return self._folded

    def places(self, value: str) -> list[tuple[int, int]]:
        """`value_places` of the text, for any value: the same places, read with its digits as 0-9 and then as typed, the
        second only when it is another reading."""
        folded = fold_digits(value)
        ways = [(self._folded_text, folded)]
        if self._folded_text is not self.text or folded != value:
            ways.append((self.text, value))
        places: list[tuple[int, int]] = []
        for t, v in ways:
            places += [(s, e) for s, e in self._read(t).places(v) if all(e <= a or s >= b for a, b in places)]
        return sorted(places)


class _Near:
    """The names of a text by the sentences they reach, for `names_near` against the places found in each round of
    `_said_again`. Each name is given once: one beside a place is hidden from then on. Reading every name of the text again
    in every round took two minutes for a sheet of 3,000 rows that each name the row before (BLD-C269, lane A)."""

    def __init__(self, text: str, people: Iterable[tuple[int, int]]) -> None:
        self.text = text
        spans, self.reach = _reach(text, people)
        self.ends = [e for _, e in spans]
        self.by: dict[int, list[int]] = {}
        for i, (_, _, a, b) in enumerate(self.reach):
            for k in range(a, b + 1):
                self.by.setdefault(k, []).append(i)
        self.given: set[int] = set()
        self.read: set[int] = set()  # the sentences read

    def beside(self, places: Iterable[Found]) -> list[Found]:
        """The names `names_near` gives for `places` that were not given before: every name that reaches the sentence where a
        place starts, and a name that runs into one in another sentence. A sentence is read once: after that, every name
        that reaches it is given."""
        out: list[Found] = []

        def give(i: int) -> None:
            if i not in self.given:
                self.given.add(i)
                s, e, _, _ = self.reach[i]
                out.append(Found(s, e, "name", self.text[s:e], "patterns"))

        for p in places:
            first, last = bisect_right(self.ends, p.start), bisect_right(self.ends, p.end - 1)
            if first not in self.read:
                self.read.add(first)
                for i in self.by.get(first, ()):
                    give(i)
            for k in range(first + 1, last + 1):
                for i in self.by.get(k, ()):
                    if p.start < self.reach[i][1] and self.reach[i][0] < p.end:
                        give(i)
        return out


def _said_again(
    text: str,
    chosen: list[Found],
    people: Callable[[], list[tuple[int, int]]],
    others: Callable[[], list[tuple[int, int]]] = list,
) -> list[Found]:
    """`chosen` (in text order, none running into another), and a name the rules hide in it wherever this text says it again,
    as whole words in any case, with the full names inside it (`names_in`); then the names beside those places, and theirs,
    until nothing more is found. The person's next save looks for each of them everywhere in the text, because the text
    hides it then (`core.known_values`): a save gives at once what the next one gives (BLD-C269). Never over a mask
    (`value_places`), and never in a colleague's or a client's name, `others` (`theirs`): of a place that runs into one,
    only the rest, as the name model cuts it. What a round adds runs into nothing found before it, so the finds stay in
    text order as they are, and each round looks only at what it adds."""
    from pii.detect import meeting

    order = list(chosen)
    starts = [f.start for f in order]

    def met(fs: Iterable[Found]) -> list[Found]:
        """Those of `order` that run into any of `fs`."""
        out: dict[Found, None] = {}
        for f in fs:
            i = bisect_left(starts, f.end)
            while i > 0 and order[i - 1].end > f.start:
                i -= 1
                out[order[i]] = None
        return list(out)

    words: _Words | None = None
    near: _Near | None = None
    theirs_at: Callable[[int, int], list[Found]] | None = None
    searched: set[str] = set()
    new = chosen
    while True:
        values: dict[str, tuple[str, str]] = {}
        for f in new:
            if f.kind != "name" or f.found_by != "patterns" or f.carried:
                continue
            words = words or _Words(text)
            if not any(len(words.at.get(w, ())) > 1 for w in words.of(f.value)):
                continue
            # A full name inside it has two words or more, and is not the whole of it (`names_in`).
            for value in (f.value, *(names_in(f.value) if len(words.of(f.value)) > 2 else [])):
                if plain(value) not in searched and words.again(value):
                    searched.add(plain(value))
                    values[value] = (f.kind, f.found_by)
        if words is None or not values:
            return order
        found = [
            Found(s, e, kind, text[s:e], by)
            for value, (kind, by) in values.items()
            for s, e in words.places(value)
        ]
        if theirs_at is None:
            theirs_at = meeting([Found(a, b, "name", text[a:b], "patterns") for a, b in others()])
        theirs = [t for f in found for t in theirs_at(f.start, f.end)]
        places = _outside(text, found, [*met(found), *dict.fromkeys(theirs)])
        # A place hidden as a name already, beside a detail through a title before it, is a place all the same: the names
        # beside it are hidden as they are beside a copy hidden here (BLD-C291, lane A).
        held = [f for f in found if any(o.kind == "name" for o in met([f])) and not theirs_at(f.start, f.end)]
        near = near or _Near(text, people())
        beside = near.beside([*places, *held])
        new = non_overlapping([*places, *_outside(text, beside, [*met(beside), *places])])
        if not new:
            return order
        for f in new:
            i = bisect_left(starts, f.start)
            starts.insert(i, f.start)
            order.insert(i, f)


# ---- offsets: the browser counts UTF-16 code units, Python counts code points ------------------------------


def from_utf16(text: str, offset: int) -> int | None:
    """The code-point offset for a UTF-16 offset in `text`, or None when it is outside or splits a character."""
    if offset < 0:
        return None
    units = 0
    for i, ch in enumerate(text):
        if units == offset:
            return i
        units += 2 if ord(ch) > 0xFFFF else 1
        if units > offset:
            return None
    return len(text) if units == offset else None


def to_utf16(text: str, offset: int) -> int:
    """The UTF-16 offset for a code-point offset in `text`."""
    return sum(2 if ord(ch) > 0xFFFF else 1 for ch in text[: max(0, offset)])


def non_overlapping(found: Iterable[Found]) -> list[Found]:
    """Highest priority first, then the longer span; in text order. What is left of a find beside a better one is hidden
    too (`_parts`)."""
    from pii.detect import settle

    return settle(found, lambda f: PRIORITY.get(f.found_by, 9), _parts)


def _parts(f: Found, over: list[Found], *, person: bool = False) -> list[Found]:
    """What is left of a find beside the better ones in `over`, each part as a find of its own: the address the assistant
    quoted with a phone in it (BLD-F119). `person`: the rules read it as a name, so a web address is no part of it."""
    from pii.detect import left_over, name_left_over

    left = (name_left_over if person else left_over)(f.start, f.value, [(c.start, c.end) for c in over])
    named = any(ch.isalpha() for _, _, value in left for ch in value)
    return [
        replace(f, start=start, end=end, value=value)
        for start, end, value in left
        # The "2" of "2 folios 4125557/89" is a count, and as a value it would be hidden all over the idea. The "12" of
        # an address is a part of it.
        if named or sum(ch.isdigit() for ch in value) > 2
    ]


_TWO_INITIALS = re.compile(r"(?:(?<![^\W\d_])[^\W\d_](?![^\W\d_])\.?\s*){2,}")


_TITLE = re.compile(f"(?:(?i:{_TITLES})|{_DEVA_TITLES})\\.?")


def also_quoted(name: Found, quote: Found) -> str | None:
    """The part of a name the rules hid that the assistant's quote from the same text covers too (BLD-C277): "Joshi" of
    "Sunita Joshi". All of it when the quote has only a title or everyday words more ("Mrs Sunita Joshi called"). None when
    the quote is about something else as well ("Sunita Joshi, 12 Lake View Road"): its own rest is a detail then."""
    if name.start <= quote.start and quote.end <= name.end:
        return quote.value
    if quote.start <= name.start and name.end <= quote.end:
        rest = [n for part in _parts(quote, [name]) for n in _named(part)]
        return name.value if all(_TITLE.fullmatch(n.value) for n in rest) else None
    s, e = max(name.start, quote.start), min(name.end, quote.end)
    return name.value[s - name.start : e - name.start] if s < e else None


def _initials(text: str, f: Found, over: list[Found]) -> list[Found]:
    """Two or more initials of `f` outside `over` ("A. K." of "A. K. Sharma"). A lone letter is none: "a" would be hidden all
    over the idea. "a/c" is none either."""
    left = _clear_of(text, f.start, f.end, over)
    return [
        replace(f, start=s, end=e, value=text[s:e]) for s, e in left if _TWO_INITIALS.fullmatch(text[s:e])
    ]


def _named(f: Found, *, read: bool = False) -> list[Found]:
    """`f` without the everyday words at its ends: the name model reads "Sunita Joshi rang" as one name. An everyday word has
    no capital and is no name in our tables; in Hindi, it is one of the words that end a name there ("ने") or shorter than
    three characters. With `read`, the rules read `f` as part of a name, and two characters are one too: "जय" of "जय जोशी"
    (BLD-C273)."""
    from pii.detect import _deva_key, _deva_lexicon, _deva_stop, _lexicon, _ordinary

    def everyday(w: str) -> bool:
        key = _deva_key(w)
        if key in _deva_stop() and key != "कुमारी":  # "Miss", and a last name too: "सुनीता कुमारी"
            return True
        if (
            w != w.lower()
            or any(w in table for table in _lexicon())
            or any(key in table for table in _deva_lexicon())
        ):
            return False
        if w != w.upper():
            return True
        return len(w) < 3 and not w.isdigit() and not (read and re.fullmatch(_INITIAL, w) is None)

    word, _ = _ordinary()
    kept = [w for w in word.finditer(f.value) if not everyday(w.group())]
    if not kept:
        return []
    s, e = kept[0].start(), kept[-1].end()
    return [replace(f, start=f.start + s, end=f.start + e, value=f.value[s:e])]


def _outside(text: str, people: Iterable[Found], finds: list[Found]) -> list[Found]:
    """These names outside `finds`; of one that runs into a find, its rest. "Sunita" of "Sunita Joshi" stayed readable when
    only "Joshi" was found, because the name was dropped whole (BLD-C270)."""
    from pii.detect import meeting

    out: list[Found] = []
    run_into = meeting(finds)
    for name in people:
        over = run_into(name.start, name.end)
        if not over:
            out.append(name)
            continue
        out += [named for part in _parts(name, over, person=True) for named in _named(part, read=True)]
        out += _initials(text, name, over)
    return out


def _with_names(text: str, parts: list[Found], names: list[Found]) -> list[Found]:
    """The names, and what is left of beaten finds outside them: of "Joshi, 12 Lake View Road, 98…10", quoted in "Sunita
    Joshi, 12 …", the full name is a detail, so that the idea's other texts are searched for it, and the address is one
    beside it. One everyday word ("called") is none: the assistant's finds are hidden in everyone's texts on the idea."""
    from pii.detect import left_over, meeting

    out = list(names)
    run_into = meeting(names)
    for part in parts:
        over = run_into(part.start, part.end)
        if not over:
            out.append(part)
            continue
        for s, e, value in left_over(part.start, part.value, [(n.start, n.end) for n in over]):
            rest = replace(part, start=s, end=e, value=value)
            out += [rest] if len(value.split()) > 1 else _named(rest)
        out += _initials(text, part, over)
    return out


def sentences(text: str) -> list[tuple[int, int]]:
    out, start = [], 0
    for m in _SENTENCE_END.finditer(text):
        out.append((start, m.end()))
        start = m.end()
    if start < len(text):
        out.append((start, len(text)))
    return out


def _reach(
    text: str, people: Iterable[tuple[int, int]]
) -> tuple[list[tuple[int, int]], list[tuple[int, int, int, int]]]:
    """The sentences of `text`, one after the other from its start to its end; and each name's place, with the first and the
    last of them that the name reaches (`names_near`)."""
    spans = sentences(text)
    out: list[tuple[int, int, int, int]] = []
    for s, e in people:
        lead = _LEAD.search(text, max(0, s - _LEAD_REACH), s)
        first = lead.start() if lead else s
        out.append(
            (
                s,
                e,
                bisect_right(spans, first, key=lambda span: span[1]),
                bisect_left(spans, e, key=lambda span: span[0]) - 1,
            )
        )
    return spans, out


def names_near(text: str, people: Iterable[tuple[int, int]], others: list[Found]) -> list[Found]:
    """A name hides only when it shares a sentence with another hidden detail (L-HIDE.detect default). BLD-C256: the
    name's sentence is every sentence its span touches ("A. K. Sharma" starts in "A."), and reaches back over the
    titles and initials just before it ("Folio … belongs to Dr. Ramesh Verma"). Both only ever hide more."""
    from pii.detect import meeting

    starts = sorted(o.start for o in others)
    run_into = meeting(others)
    spans, reach = _reach(text, people)
    return [
        Found(s, e, "name", text[s:e], "patterns")
        for s, e, a, b in reach
        if bisect_left(starts, spans[a][0]) < bisect_left(starts, spans[b][1]) or run_into(s, e)
    ]


def people_in(conn: Conn | None, text: str, d: Any = None) -> list[tuple[int, int]]:
    """Spans of people's names that are not colleagues (Presidio + KFin recognisers, `pii.detect`). A text in
    Devanagari has no capital letters and is read too (BLD-C247), as is a known given name and surname typed in
    lower case (BLD-C251)."""
    from pii.detect import Directory, detect, directory, may_hold_names

    if not may_hold_names(text):
        return []

    if d is None:
        d = directory(conn) if conn is not None else Directory().compile()
    people = [
        (f.start, f.end)
        for f in detect(text, d, kfin_domains=get_settings().kfin_domains, births=False)
        if f.type == "PERSON"
    ]
    # A longer find of the name model can end inside a full name our tables know: "Kiran Raxqzv Ravi Kumar", "Sharma". The
    # two are then one, or no value would hold "Ravi Kumar Sharma" (BLD-C272). The names are read once: a list can be long.
    inside = {i for a, b in _full_names(text) for i in range(a + 1, b)} if len(people) > 1 else set()
    out: list[tuple[int, int]] = []
    for s, e in sorted(people):
        if out and s in inside and not text[out[-1][1] : s].strip():
            out[-1] = (out[-1][0], e)
        else:
            out.append((s, e))
    return out


def theirs(conn: Conn | None, text: str, d: Any = None) -> list[tuple[int, int]]:
    """Spans of a colleague's or a client's name in `text`, as the directory reads them for `pii.detect.detect`. The name model
    never reads them as a customer's, so neither does a name said again: "Aditya Birla" of "Aditya Birla Sun Life" is the
    client's, beside a customer named "Aditya Birla" (BLD-C276, BLD-C269)."""
    from pii.detect import Directory, directory

    if d is None:
        d = directory(conn) if conn is not None else Directory().compile()
    spans = [m.span() for m in d._name_re.finditer(text)] if d._name_re is not None else []
    return spans + [m.span() for rx, _ in d._client_res for m in rx.finditer(text)]


def first_names(conn: Conn | None, text: str) -> list[tuple[int, int]]:
    """Spans of people's names in `text` as r8 read them: without what only the second tables find (`pii.detect.detect`'s
    `more`), each as found, not joined to the one beside it as `people_in` joins them. For the old words a save replaces
    (BLD-C279, `core._hide`): customers typed in a row are one longer value now, and a name said alone in the new words
    was not looked for. In the worker only; nothing of it is logged."""
    from pii.detect import Directory, detect, directory, may_hold_names

    if not may_hold_names(text):
        return []
    d = directory(conn) if conn is not None else Directory().compile()
    found = detect(text, d, kfin_domains=get_settings().kfin_domains, births=False, more=False)
    return sorted((f.start, f.end) for f in found if f.type == "PERSON")


def _threshold() -> float:
    try:
        from rules import load_rule

        t = load_rule(Path(get_settings().company_repo_path), "thresholds").data["gatekeeper"]
        return float(t["personal_data_block"])
    except Exception:  # an unreadable rules file must not stop hiding; the stricter default applies
        return 0.5


def gatekeeper_kind(data_type: str, value: str) -> str | None:
    kind = config().gatekeeper_kinds.get(data_type, "name")
    if kind is None:
        return None
    by_pattern = classify(value)
    if by_pattern != "name" and kind in ("account", "pan"):
        return by_pattern  # "account_or_folio_number" that is a folio; a "government_id" that is an Aadhaar
    if kind == "account" and re.search(r"(?i)folio", value):
        return "folio"
    return kind


@dataclass(frozen=True)
class Gate:
    """The gatekeeper's finds for one text. `skipped` is the gateway's error code when it could not run (the text
    then goes on with the patterns and names only, and a re-check is queued, BLD-C067). `text_hash`: the sha256 of
    the exact text the finds belong to, set by `hide.gate` (BLD-C234), so hide uses them only for that text. It is
    kept in memory only: never logged, stored or sent. A gate with no hash (a file's pieces, `hide/files.py`) is
    used as given. `checked`: the gatekeeper's check of this text is complete (it answered, or the text is blank).
    False while the assistant is off or the gateway failed: the sealed words then wait for the re-check sweep
    (`hide/recheck.py` `queue_unchecked`, BLD-C231)."""

    finds: list[Found]
    skipped: str | None = None
    switched_off: bool = False
    text_hash: str | None = None
    checked: bool = False


def text_hash(text: str) -> str:
    """The key that ties a gate to one exact text (BLD-C234). In memory only (non-negotiable 3)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def usable(gate: Gate | None, text: str) -> Gate | None:
    """`gate` if hide may use it for `text`: one with no hash (a file's pieces, as given) or one asked about this
    exact text. None otherwise, and hide then asks the gatekeeper itself (BLD-C234)."""
    if gate is None or gate.text_hash is None or gate.text_hash == text_hash(text):
        return gate
    return None


def gatekeeper_finds(conn: Conn, text: str, scope: str) -> Gate:
    """The gatekeeper's finds, mapped back to positions in `text`. Empty when the assistant is off or failed: the
    patterns have already run, and the person's draft must not wait on the model."""
    from core import killswitch

    if not text.strip():
        return Gate([], checked=True)  # nothing to check
    if not killswitch.is_on("ai.all", conn):
        return Gate([])  # not checked: the re-check sweep asks once the assistant is back (BLD-C231)
    from gateway import AgentFailed, AgentSwitchedOff, run_agent
    from pii import vault
    from pii.restore import restore

    try:
        out = run_agent("gatekeeper", {"mode": "submission", "submission": {"text": text}}, scope, conn=conn)
    except AgentFailed as exc:
        log.info("hide.gatekeeper_skipped", reason_code=exc.code)
        return Gate([], exc.code, isinstance(exc, AgentSwitchedOff))
    mapping = vault.mapping(conn, scope)
    found: list[Found] = []
    for tag in out.data.get("investor_context_tags") or []:
        if tag in mapping:
            value = mapping[tag][1]
            found.extend(Found(s, e, "name", text[s:e], "gatekeeper") for s, e in occurrences(text, value))
    floor = _threshold()
    for span in (out.data.get("personal_data") or {}).get("spans") or []:
        if float(span.get("confidence", 0)) < floor:
            continue
        quote = str(restore(str(span.get("quote", "")), mapping, "real")).strip()
        if not quote or "[[" in quote:
            continue
        kind = gatekeeper_kind(str(span.get("data_type", "other")), quote)
        if kind is None:
            continue
        found.extend(Found(s, e, kind, quote, "gatekeeper") for s, e in occurrences(text, quote))
    return Gate(found, checked=True)


def find(
    conn: Conn | None,
    text: str,
    *,
    scope: str | None = None,
    known: Mapping[str, tuple[str, str]] | None = None,
    gatekeeper: bool = True,
    names: bool = True,
    directory: Any = None,
    gate: Iterable[Found] = (),
    carried: Mapping[str, tuple[str, str]] | None = None,
    masked: bool = False,
    everywhere: Iterable[str] = (),
) -> list[Found]:
    """Everything to hide in `text`, non-overlapping, in text order. Nothing is stored. `gate`: gatekeeper finds the
    caller already has (`hide_into` asks the model before it takes the idea's lock). `known`: values hidden wherever they
    stand, which count as a detail for the names beside them. `carried`: what the person hid in their other texts on the
    idea (BLD-C265), added to everything found without it. `masked`: the text may be a copy that is masked already, with no
    words behind it to read; a mask in it is left as it is and counts as a detail for the names beside it.

    A known or carried name that only the rules found is not looked for in a colleague's or a client's name (`theirs`), as a
    name said again is not (BLD-C269, part 2). `everywhere`: values someone chose to hide (`core.chosen_values`), looked for
    there too, as the sweeps hide them."""
    from pii.detect import meeting

    masks = _masks_in(text) if masked else []

    @cache  # read once, and only when it is needed
    def everyone() -> list[tuple[int, int]]:
        over = meeting(masks)
        return [
            place for s, e in people_in(conn, text, directory) for place in _clear_of(text, s, e, over(s, e))
        ]

    @cache
    def others() -> list[tuple[int, int]]:
        return theirs(conn, text, directory)

    apart = _apart(text, others, {plain(v) for v in everywhere})
    found = apart(known_finds(text, known or {})) + pattern_finds(text) + list(gate)
    if gatekeeper and conn is not None and scope is not None:
        found += gatekeeper_finds(conn, text, scope).finds
    # A number found over a mask is hidden, as without `masked`: the dots were typed before it.
    run_into = meeting(found)
    masks = [m for m in masks if not run_into(m.start, m.end)]
    found += [m for m in masks if m.kind != "name"]
    chosen = non_overlapping(found)
    if names and chosen:
        as_found = set(found)
        whole = [f for f in chosen if f in as_found]
        # A find that lost to a better one is still a detail for the names in its sentence.
        near = _outside(text, names_near(text, everyone(), chosen + found), whole)
        chosen = non_overlapping(whole + _with_names(text, [f for f in chosen if f not in as_found], near))
        chosen = _said_again(text, chosen, everyone, others)
    places = apart(carried_finds(text, carried or {}))  # never over a mask (`value_places`)
    places += [m for m in masks if m.kind == "name"]  # as a carried name: hides only a name in our tables
    if places:
        chosen = _with_carried(text, chosen, places, everyone if names else list, apart)
    return [f for f in chosen if f.found_by != MASK]


def _apart(
    text: str, others: Callable[[], list[tuple[int, int]]], keep: Container[str]
) -> Callable[[list[Found]], list[Found]]:
    """Of a list of places: a name only the rules found, and nobody chose to hide (`keep`, its `plain` form), is not taken in
    a colleague's or a client's name (`others`); of one that runs into one, only the rest, as the name model cuts it. So the
    next save, and a text the name is carried into, read those names as the first save does (BLD-C269, part 2)."""
    from pii.detect import meeting

    at: Callable[[int, int], list[Found]] | None = None

    def apart(places: list[Found]) -> list[Found]:
        nonlocal at
        out: list[Found] = []
        for f in places:
            if f.kind != "name" or f.found_by != "patterns" or plain(f.value) in keep:
                out.append(f)
                continue
            if at is None:
                at = meeting([Found(a, b, "name", text[a:b], "patterns") for a, b in others()])
            over = at(f.start, f.end)
            out += _outside(text, [f], over) if over else [f]
        return out

    return apart
