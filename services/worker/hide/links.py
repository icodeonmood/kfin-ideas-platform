"""A customer's detail in a link's address or a file's name (L-HIDE.files, DEC-103; BLD-F121, BLD-F123).

An address writes a space as "%20" or "+", a "/" inside a value as "%2F", and one Hindi digit as nine characters. The rules
read words, so "call%2098765%2043210" had no phone in it. `find` reads the address as it is typed and decoded, and hides
what either reading finds. A find covers the whole of each piece it touches, never half of one, so what is left does not
decode to the detail. A sign-in or redirect link has a whole address in it, encoded again ("%2520"), so what is decoded is
read and decoded again, `DECODED` times at most. An address is only ever read here, never opened (non-negotiable 8).

People also write a space as "_", "-" or "." in the name of a file, and "_" or "-" in a link: "KYC_Sunita_Joshi.pdf". The last
reading has spaces there (`spaced`), and the one before it for "_" alone: "Anne-Marie_Joshi.pdf", "A._K._Sharma.pdf". A file's
name is read like an address, as one saved from a page can have "%20" in it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from core.db import Conn
from hide import detect
from hide.detect import Found
from pii.detect import known_names

Place = tuple[int, int]

DECODED = 3

_ESCAPES = re.compile(r"(?:%[0-9A-Fa-f]{2})+")
_MARKS = re.compile(r"[/?&=#:]")
_PARTS = re.compile(r"[^\s/?&=#:](?:[^/?&=#:]*[^\s/?&=#:])?")
# What joins two words, and a "_" beside a space or at either end. Never what joins two numbers:
# "PXL_20261130_141314598.jpg" would read as an account number.
_LOW = r"(?<![\d_])_+|_+(?![\d_])"
_LOWS = re.compile(_LOW)
_JOINS = re.compile(rf"(?<=[^\s_.-])(?:(?<!\d)(?:[_-]+|\.)|(?:[_-]+|\.)(?!\d))(?=[^\s_.-])|{_LOW}")
_ENDING = re.compile(
    r"(?i)\.(?:pdf|docx?|xlsx?|pptx?|csv|md|txt|html?|zip|png|jpe?g|heic|eml|msg)(?=[?#&/]|$)"
)
# Read as it is typed, with the ending of a file: the host of an address, and an email address.
_AS_TYPED = re.compile(rf"{_ENDING.pattern}|[a-z][a-z0-9+.-]*://[^\s/?#]*|[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _character(raw: bytes) -> str | None:
    """The one character these bytes are, if they are one the database can keep."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if len(text) == 1 and text != "\x00" else None


def decoded(address: str, *, again: bool = False) -> tuple[str, list[Place]]:
    """The address decoded once, and for each character of it the place in `address` it is written at. An escape that is
    not a character stays as typed, its three characters all at the place of the whole escape. A "+" is read as a space
    everywhere: strictly it is one only after the "?", but maps and search pages write it in the path too, and the "+" of
    "+91" is there in the reading as typed. In what was decoded before (`again`) it is one only straight after a letter or a
    digit: there the "+" of "+91" was written "%2B"."""
    text: list[str] = []
    at: list[Place] = []
    i = 0
    while i < len(address):
        run = _ESCAPES.match(address, i)
        if run is None:
            space = address[i] == "+" and (not again or address[i - 1 : i].isalnum())
            text.append(" " if space else address[i])
            at.append((i, i + 1))
            i += 1
            continue
        raw = bytes.fromhex(run.group().replace("%", ""))
        while raw:
            size = next((n for n in range(1, min(4, len(raw)) + 1) if _character(raw[:n])), 0)
            place = (i, i + 3 * (size or 1))
            piece = _character(raw[:size]) or address[i : i + 3]
            text.append(piece)
            at += [place] * len(piece)
            raw, i = raw[size or 1 :], place[1]
    return "".join(text), at


def spaced(text: str, joins: re.Pattern[str] = _JOINS) -> str:
    """`text` with a space for each "_", "-" and "." that joins two words (`joins`), as long as it was. An address keeps its
    dots; a file's name never has a "/"."""
    stay = [m.span() for m in _AS_TYPED.finditer(text)]
    dots = "/" not in text

    def space(m: re.Match[str]) -> str:
        as_typed = (m.group() == "." and not dots) or any(s < m.end() and m.start() < e for s, e in stay)
        return m.group() if as_typed else " " * len(m.group())

    return joins.sub(space, text)


def _readings(address: str) -> list[tuple[str, list[Place]]]:
    """The address as typed, decoded once, and again while that changes it, and the last of these with spaces for its "_",
    then for all that joins its words: (the text, the place in `address` of each of its characters)."""
    out = [(address, [(i, i + 1) for i in range(len(address))])]
    while len(out) <= DECODED:
        before, places = out[-1]
        text, at = decoded(before, again=len(out) > 1)
        if text == before:
            break
        out.append((text, [(places[s][0], places[e - 1][1]) for s, e in at]))
    text, places = out[-1]
    out += [(words, places) for words in dict.fromkeys((spaced(text, _LOWS), spaced(text))) if words != text]
    return out


def _names_alone(f: Found) -> list[Found]:
    """A name the rules found in a decoded address, without the address: "…/lookup?name=Sunita Joshi&pan" is read whole as one
    person. Of one with the marks of an address in it, the parts between them that have a name our tables know. One with no
    letter is none."""
    if (f.kind, f.found_by) != ("name", "patterns") or f.carried:
        return [f]
    if not _MARKS.search(f.value):
        return [f] if any(ch.isalpha() for ch in f.value) else []
    return [
        replace(f, start=f.start + m.start(), end=f.start + m.end(), value=m.group())
        for m in _PARTS.finditer(f.value)
        if known_names(m.group())
    ]


def _ending_off(text: str, f: Found) -> list[Found]:
    """A name the rules found, without the ending of the file: "Sunita Joshi.pdf" is read whole as one person, and ".pdf" or
    "pdf" beside a mask as another."""
    ending = None
    if (f.kind, f.found_by) == ("name", "patterns") and not f.carried:
        ending = _ENDING.search(text, max(f.start - 1, 0), f.end)
    if ending is None or ending.end() != f.end:
        return [f]
    value = text[f.start : ending.start()]
    return [replace(f, end=ending.start(), value=value)] if any(ch.isalnum() for ch in value) else []


def find(
    conn: Conn | None, address: str, *, known: Mapping[str, tuple[str, str]] | None = None, **options: Any
) -> list[Found]:
    """`detect.find` for an address or a file's name: what any reading finds, at its place in `address`, with the value as it
    reads decoded. Where two overlap they are one detail, the one decoded furthest, over the whole of both; it is only
    `carried` (BLD-C265) when both are."""

    def read(text: str, at: list[Place]) -> list[Found]:
        found = [
            part for f in detect.find(conn, text, known=known, **options) for part in _ending_off(text, f)
        ]
        if text != address:
            found = [part for f in found for part in _names_alone(f)]
        return [replace(f, start=at[f.start][0], end=at[f.end - 1][1]) for f in found]

    *earlier, (text, at) = _readings(address)
    finds = read(text, at)
    for f in (f for reading in reversed(earlier) for f in read(*reading)):
        pieces = [
            (place, ch) for place, ch in zip(at, text, strict=True) if place[0] < f.end and f.start < place[1]
        ]
        over = [d for d in finds if d.start < pieces[-1][0][1] and pieces[0][0][0] < d.end]
        if over:  # "%209876543210" as typed: the digits of the space before a phone are not a part of it
            pieces = [(place, ch) for place, ch in pieces if ch.isalnum() or place[1] - place[0] == 1]
        elif not any(ch.isalnum() for _, ch in pieces):  # "folio%252520list": the "252520" is only a space
            continue
        finds = [d for d in finds if d not in over]
        both = [(d.start, d.end) for d in over] + [place for place, _ in pieces]
        best = min(over, key=lambda d: d.carried, default=f)
        finds.append(
            replace(best, start=min(both)[0], end=max(e for _, e in both), carried=best.carried and f.carried)
        )
    return sorted(finds, key=lambda f: f.start)


def same_value(value: str, address: str) -> bool:
    """`detect.same_value` for a piece of an address: one of its readings is `value`."""
    return any(detect.same_value(value, text) for text, _ in _readings(address))


def value_places(address: str, value: str) -> list[Place]:
    """`detect.value_places` for an address: every place of `value` in any reading, the one decoded furthest first."""
    places: list[Place] = []
    for text, at in reversed(_readings(address)):
        found = [(at[s][0], at[e - 1][1]) for s, e in detect.value_places(text, value)]
        places += [(s, e) for s, e in found if all(e <= a or s >= b for a, b in places)]
    return sorted(places)
