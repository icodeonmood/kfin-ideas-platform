"""A customer's detail in a link's address (L-HIDE.files, DEC-103; BLD-F121).

An address writes a space as "%20" or "+", a "/" inside a value as "%2F", and one Hindi digit as nine characters. The rules
read words, so "call%2098765%2043210" had no phone in it. `find` reads the address twice, as it is typed and decoded, and
hides what either reading finds. A find covers the whole of each piece it touches, never half of
one, so what is left does not decode to the detail. The address is decoded once: one that was encoded twice ("%2520") is
read as if typed with "%20" in it. It is only ever read here, never opened (non-negotiable 8).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from core.db import Conn
from hide import detect
from hide.detect import Found

Place = tuple[int, int]

_ESCAPES = re.compile(r"(?:%[0-9A-Fa-f]{2})+")


def _character(raw: bytes) -> str | None:
    """The one character these bytes are, if they are one the database can keep."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if len(text) == 1 and text != "\x00" else None


def decoded(address: str) -> tuple[str, list[Place]]:
    """The address decoded once, and for each character of it the place in `address` it is written at. An escape that is
    not a character stays as typed, its three characters all at the place of the whole escape. A "+" is read as a space
    everywhere: strictly it is one only after the "?", but maps and search pages write it in the path too, and the "+" of
    "+91" is there in the reading as typed."""
    text: list[str] = []
    at: list[Place] = []
    i = 0
    while i < len(address):
        run = _ESCAPES.match(address, i)
        if run is None:
            text.append(" " if address[i] == "+" else address[i])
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


def find(
    conn: Conn | None, address: str, *, known: Mapping[str, tuple[str, str]] | None = None, **options: Any
) -> list[Found]:
    """`detect.find` for an address: what either reading finds, at its place in `address`, with the value as it reads
    decoded. Where the two overlap they are one detail, the decoded one, over the whole of both; it is only `carried`
    (BLD-C265) when both are."""
    text, at = decoded(address)
    typed = detect.find(conn, address, known=known, **options)
    if text == address:
        return typed
    finds = [
        replace(f, start=at[f.start][0], end=at[f.end - 1][1])
        for f in detect.find(conn, text, known=known, **options)
    ]
    for f in typed:
        pieces = [
            (place, ch) for place, ch in zip(at, text, strict=True) if place[0] < f.end and f.start < place[1]
        ]
        over = [d for d in finds if d.start < pieces[-1][0][1] and pieces[0][0][0] < d.end]
        if over:  # "%209876543210" as typed: the digits of the space before a phone are not a part of it
            pieces = [(place, ch) for place, ch in pieces if ch.isalnum() or place[1] - place[0] == 1]
        finds = [d for d in finds if d not in over]
        both = [(d.start, d.end) for d in over] + [place for place, _ in pieces]
        best = min(over, key=lambda d: d.carried, default=f)
        finds.append(
            replace(best, start=min(both)[0], end=max(e for _, e in both), carried=best.carried and f.carried)
        )
    return sorted(finds, key=lambda f: f.start)


def value_places(address: str, value: str) -> list[Place]:
    """`detect.value_places` for an address: every place of `value` in either reading."""
    text, at = decoded(address)
    places = [(at[s][0], at[e - 1][1]) for s, e in detect.value_places(text, value)]
    typed = detect.value_places(address, value)
    return sorted(places + [(s, e) for s, e in typed if all(e <= a or s >= b for a, b in places)])
