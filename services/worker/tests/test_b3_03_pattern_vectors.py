"""AT-B3-03 (Python half): every pattern in §4.2 step 2 blocks or warns as specified on the shared generated
vectors; masked Aadhaar is allowed; a KFin-domain email only warns. The TypeScript half
(apps/web/tests/unit/pattern-vectors.test.ts) must reproduce the `python` matches exactly."""

import random
import time

from pii.patterns import scan
from pii.vectors import _long_email, build, slow_lines


def test_vectors_meet_their_expectations() -> None:
    data = build(n=20)
    assert data["count"] >= 300
    wrong = []
    for v in data["vectors"]:
        blocks = any(m["action"] == "block" for m in v["python"])
        warns = any(m["action"] == "warn" for m in v["python"]) and not blocks
        ids = {m["pattern"] for m in v["python"]}
        exp = v["expect"]
        if blocks != exp["blocks"] or (exp["warns"] and not warns) or (not exp["warns"] and warns):
            wrong.append(f"{v['id']}: blocks={blocks} warns={warns}")
        elif exp["patterns"] and not ids & set(exp["patterns"]):
            wrong.append(f"{v['id']}: found {sorted(ids)}")
    assert wrong == []


def test_every_pattern_is_exercised() -> None:
    from pii.patterns import load_rules

    seen = {m["pattern"] for v in build(n=20)["vectors"] for m in v["python"]}
    assert {p.id for p in load_rules().patterns} <= seen


def test_bld_f119_every_pattern_reads_a_long_line_at_once() -> None:
    """Lane A's and lane E's review: a rule that takes twice as long for each more "2000" in a row, or with the square
    of a run's length, holds up the worker, the web server or the browser. On a Mac the slowest line takes 0.3 s."""
    for line in slow_lines():
        text = line["start"] + line["piece"] * line["times"] + line["end"]
        start = time.perf_counter()
        scan(text)
        took = time.perf_counter() - start
        assert took < 2, (line["start"], line["piece"], line["times"], line["end"])


def test_bld_f119_a_long_email_address_is_found_whole() -> None:
    rng = random.Random()
    for local in (1, 63, 64, 65, 200):
        address = _long_email(rng, local)
        text = f"Mail {address} about it"
        assert [text[m.start : m.end] for m in scan(text) if m.pattern_id == "email"] == [address]
