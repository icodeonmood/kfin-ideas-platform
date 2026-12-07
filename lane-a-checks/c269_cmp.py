"""BLD-C269 part 1's counts (lane A, W-710), from c269_run.py's lines. args: texts.jsonl [blob.jsonl]
1. The gain: a customer's name hidden beside a detail (main's first save hides the "first" place whole), said again with
   none beside it: each place whole / partly / not hidden on main's first save, now, and main's next save.
2. The price, against main's first save: any letter newly hidden in what is not a customer's (colleague, client, ordinary
   word, a person not in the directory, the word classes, a first name alone), and outside every labelled span; and whether
   main's next save already hid it.
3. The first save now hides a letter main's next save does not (should be none); the next save now changes anything (should
   be none); a letter main's first save hid is readable now (should be none).
With blob.jsonl: main's own detect.py gave the same m1 and m2 as the switch-off, text by text."""
import collections, json, sys

CUSTOMER = {"first", "again", "other customer"}


def load(p):
    out, meta = {}, []
    for line in open(p, encoding="utf-8"):
        if not line.startswith("["):
            continue
        r = json.loads(line)
        (out.__setitem__(r[0], r) if isinstance(r[0], int) else meta.append(r))
    return out, meta


def covered(spans):
    c = set()
    for s, e in spans:
        c.update(range(s, e))
    return c


def letters(x, a, b):
    return {i for i in range(a, b) if x[i].isalnum()}


def state(L, cov):
    return "whole" if L <= cov else ("partly" if L & cov else "none")


def show(x, spans):
    return [x[s:e] for s, e in spans]


texts, meta = load(sys.argv[1])
print("meta:", meta)
print("texts:", len(texts), dict(collections.Counter(r[1] for r in texts.values())))
if len(sys.argv) > 2:
    blob, _ = load(sys.argv[2])
    assert blob.keys() == texts.keys(), "blob: not the same texts"
    bad = [i for i in texts if blob[i][3] != texts[i][3] or blob[i][5] != texts[i][5] or blob[i][7] != texts[i][7]]
    print(f"blob check: main's own detect.py against the switch-off, m1 and m2 differ in {len(bad)} of {len(texts)} texts")
    for i in bad[:5]:
        print("   ", repr(texts[i][3]), "\n      switch-off m1", show(texts[i][3], texts[i][5]), "main m1", show(texts[i][3], blob[i][5]))

gain = collections.defaultdict(collections.Counter); gain_ex = collections.defaultdict(list); pop = collections.Counter()
price = collections.defaultdict(collections.Counter); price_ex = collections.defaultdict(list)
loose = collections.Counter(); loose_ex = []
beyond = collections.Counter(); beyond_ex = []; under = collections.Counter(); under_ex = []
moved = collections.Counter(); moved_ex = []; lost = collections.Counter(); lost_ex = []
for i, r in sorted(texts.items()):
    _, grp, cls, x, labels, m1, n1, m2, n2 = r
    c1, cn, c2, cn2 = covered(m1), covered(n1), covered(m2), covered(n2)
    alnum = lambda c: {j for j in c if x[j].isalnum()}  # noqa: E731
    first = [letters(x, a, b) for lab, a, b in labels if lab == "first"]
    hid_first = bool(first) and all(L <= c1 for L in first)
    pop[(grp, hid_first)] += 1
    if hid_first:
        for lab, a, b in labels:
            if lab in ("again", "other customer", "first name alone"):
                L = letters(x, a, b); key = (grp, lab, cls)
                g = gain[key]; g["places"] += 1
                for name, cov in (("main", c1), ("now", cn), ("main next", c2)):
                    g[f"{name} {state(L, cov)}"] += 1
                if state(L, c1) != state(L, cn) and len(gain_ex[(grp, lab)]) < 3:
                    gain_ex[(grp, lab)].append((x, show(x, m1), show(x, n1)))
    # the price: what is not a customer's
    for lab, a, b in labels:
        L = letters(x, a, b)
        if lab in CUSTOMER:
            continue
        key = (lab, cls.split("|")[0] if grp != "colleague" else cls)
        p = price[key]; p["spans"] += 1
        p["main"] += bool(L & c1); new = bool((L & cn) - c1); p["new"] += new; p["new, main next too"] += new and bool((L & cn) - c1 <= c2)
        p["main first hid the customer"] += hid_first
        if new and len(price_ex[lab]) < 4:
            price_ex[lab].append((x, show(x, m1), show(x, n1)))
    labelled = set().union(*(set(range(a, b)) for _, a, b in labels)) if labels else set()
    extra = alnum(cn - c1) - labelled
    if extra:
        loose[grp] += 1
        if len(loose_ex) < 6:
            loose_ex.append((x, show(x, m1), show(x, n1)))
    more = alnum(cn - c2)
    if more:
        beyond[(grp, cls)] += 1
        if len(beyond_ex) < 8:
            beyond_ex.append((x, show(x, m2), show(x, n1)))
    less = alnum(c2 - cn)
    if less:
        under[(grp, cls)] += 1
        if len(under_ex) < 8:
            under_ex.append((x, show(x, m2), show(x, n1)))
    if alnum(cn2) != alnum(cn):
        moved[(grp, cls)] += 1
        if len(moved_ex) < 6:
            moved_ex.append((x, show(x, n1), show(x, n2)))
    gone = alnum(c1 - cn)
    if gone:
        lost[(grp, cls)] += 1
        if len(lost_ex) < 6:
            lost_ex.append((x, show(x, m1), show(x, n1)))

print("\nwhich texts count: main's first save hid the customer's first place whole (True) or not (False):", dict(pop))
print("\n1. THE GAIN: places said again, readable (not hidden or partly) on main's first save -> now; main's next save")
tot = collections.defaultdict(collections.Counter)
for (grp, lab, cls), g in sorted(gain.items()):
    rd = lambda n: g[f"{n} none"] + g[f"{n} partly"]  # noqa: E731
    tot[(grp, lab)].update({"places": g["places"], "main": rd("main"), "now": rd("now"), "next": rd("main next"),
                            "now partly": g["now partly"], "main partly": g["main partly"]})
    print(f"   {grp:9s} {lab:17s} {cls[:66]:66s} places {g['places']:4d} | readable main {rd('main'):4d} -> now {rd('now'):4d} (partly {g['now partly']}) | main next {rd('main next'):4d}")
for (grp, lab), t in sorted(tot.items()):
    print(f"   ALL {grp:9s} {lab:17s} places {t['places']:5d} | readable main {t['main']:5d} (partly {t['main partly']}) -> now {t['now']:5d} (partly {t['now partly']}) | main next {t['next']:5d}")
for (grp, lab), rows in sorted(gain_ex.items()):
    for x, a_, b_ in rows:
        print(f"   e.g. {grp} {lab}: {x!r}\n        main {a_} -> now {b_}")
print("\n2. THE PRICE: spans that are not a customer's with a letter newly hidden now (main's first save as base); main's next save too")
for key, p in sorted(price.items()):
    print(f"   {key[0]:28s} {key[1][:62]:62s} {p['new']:4d} new of {p['spans']:4d} (main had {p['main']:3d}; main next too {p['new, main next too']:4d}; customer hidden first {p['main first hid the customer']:4d})")
for lab, rows in sorted(price_ex.items()):
    for x, a_, b_ in rows:
        print(f"   e.g. {lab}: {x!r}\n        main {a_} -> now {b_}")
print(f"   letters newly hidden outside every labelled span, texts: {dict(loose)}")
for x, a_, b_ in loose_ex:
    print(f"   e.g. {x!r}\n        main {a_} -> now {b_}")
print(f"\n3a. the first save now hides a letter main's next save does not, texts: {sum(beyond.values())} {dict(beyond)}")
for x, a_, b_ in beyond_ex:
    print(f"   e.g. {x!r}\n        main next {a_} -> now {b_}")
print(f"3b. main's next save hides a letter the first save now does not (the other way), texts: {sum(under.values())}")
for k, v in sorted(under.items()):
    print(f"      {k[0]} {k[1][:80]}: {v}")
for x, a_, b_ in under_ex:
    print(f"   e.g. {x!r}\n        main next {a_} -> now {b_}")
print(f"3c. the next save now changes a hidden letter, texts: {sum(moved.values())} {dict(moved)}")
for x, a_, b_ in moved_ex:
    print(f"   e.g. {x!r}\n        now {a_} -> next {b_}")
print(f"3d. a letter main's first save hid is readable now, texts: {sum(lost.values())} {dict(lost)}")
for x, a_, b_ in lost_ex:
    print(f"   e.g. {x!r}\n        main {a_} -> now {b_}")
