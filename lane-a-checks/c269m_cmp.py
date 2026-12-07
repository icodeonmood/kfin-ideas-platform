"""Lane A: C269 part 2 on its merged tip. args: base.jsonl (c269m_run.py on main a302e051), new.jsonl (on 57c698d0).
Letters only (alphanumerics), as in the earlier counts.
1. On each build: texts where the next save, or carried, hides other letters than the first save (part 2 wants 0 for the
   next save on 57c698d0; carried keeps the possessive "s" of runs 47907022978/47908059914).
2. 57c698d0 against main, for each save: texts that changed, letters newly hidden and no longer hidden, by labelled span
   (customer, colleague, client, other), and whether the text is one where main's next save differs from its first ((c)).
3. `names_in` on the corpus' rules-only names: what 57c698d0 adds or drops against main, and whether each added one is a
   `_tails` of the name (T2).
4. The pairs (colleagues 0 of 300) and 5. the chosen cases, as each build gives them."""
import collections, json, sys

CUSTOMER = {"first", "again", "other customer", "first name alone"}


def rows(p):
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.startswith("[")]


B, N = rows(sys.argv[1]), rows(sys.argv[2])
base = {r[0]: r for r in B if isinstance(r[0], int)}
new = {r[0]: r for r in N if isinstance(r[0], int)}
out = lambda *a: print(json.dumps(a, ensure_ascii=False), flush=True)  # noqa: E731
out("builds", next(r for r in B if r[0] == "build"), next(r for r in N if r[0] == "build"))
assert base.keys() == new.keys() and all(base[i][1:5] == new[i][1:5] for i in base), "not the same corpus"
out("texts", len(base))


def cov(x, spans):
    return frozenset(j for s, e in spans for j in range(s, e) if x[j].isalnum())


def kind_of(lab):
    return "customer" if lab in CUSTOMER else lab if lab in ("colleague", "client") else f"other ({lab})"


def where(x, labels, diff):
    hit = sorted({kind_of(lab) for lab, s, e in labels if diff & set(range(s, e))})
    if diff - {j for _, s, e in labels for j in range(s, e)}:
        hit.append("outside every label")
    return hit


SAVES = ((5, "first save"), (6, "next save"), (7, "carried"))
# ---- 1 ----
c_main = set()
for name, rs in (("main a302e051", base), ("57c698d0", new)):
    for k, save in ((6, "next save"), (7, "carried")):
        c = collections.Counter()
        ex = []
        diffs = set()
        for i, r in rs.items():
            x, labels = r[3], r[4]
            a, b = cov(x, r[5]), cov(x, r[k])
            if a == b:
                continue
            diffs.add(i)
            more, less = b - a, a - b
            poss = bool(more) and not less and all(x[j] == "s" and x[j - 1] == "'" for j in more)
            for w in where(x, labels, more | less):
                c[f"{'possessive s only' if poss else 'more' if more and not less else 'less' if less and not more else 'more and less'} | {w}"] += 1
            if not poss and len(ex) < 4:
                ex.append((x, [x[s:e] for s, e in r[5]], [x[s:e] for s, e in r[k]]))
        if name.startswith("main") and k == 6:
            c_main = diffs
        out(name, f"{save} differs from the first save", len(diffs), dict(sorted(c.items())))
        for e in ex:
            out("   e.g.", *e)

# ---- 2 ----
for k, save in SAVES:
    c = collections.Counter()
    ex = collections.defaultdict(list)
    n = 0
    for i in sorted(base):
        x, labels = base[i][3], base[i][4]
        a, b = cov(x, base[i][k]), cov(x, new[i][k])
        if a == b:
            continue
        n += 1
        for what, diff in (("newly hidden", b - a), ("NO LONGER hidden", a - b)):
            if not diff:
                continue
            for w in where(x, labels, diff):
                key = f"{what} | {w} | {'(c): main next save != first' if i in c_main else 'NOT a (c) text'}"
                c[key] += 1
                if len(ex[key]) < 3:
                    ex[key].append((x, [x[s:e] for s, e in base[i][k]], [x[s:e] for s, e in new[i][k]]))
    out(f"57c698d0 vs main: {save}: texts that changed", n)
    for key, v in sorted(c.items()):
        out("   ", key, v)
        for e in ex[key]:
            out("      e.g.", *e)

# ---- 3 ----
tag = lambda rs, t: next(r[1] for r in rs if r[0] == t)  # noqa: E731
ni_b, ni_n, tails = tag(B, "names_in"), tag(N, "names_in"), tag(N, "tails")
out("rules-only names in the corpus' first saves", len(ni_b), len(ni_n), "same names" if ni_b.keys() == ni_n.keys() else "NOT the same names")
c3 = collections.Counter()
e3 = collections.defaultdict(list)
for v in ni_n:
    for t in ni_n[v]:
        if t not in ni_b.get(v, []):
            key = "added, a _tails of it (T2)" if t in tails[v] else "added, NOT a _tails of it"
            c3[key] += 1
            e3[key].append((v, t))
    for t in ni_b.get(v, []):
        if t not in ni_n[v]:
            c3["given on main, NOT on 57c698d0"] += 1
            e3["given on main, NOT on 57c698d0"].append((v, t))
out("names_in, 57c698d0 vs main", dict(c3), "distinct tails", len({t for v in tails for t in tails[v]}))
for key, e in e3.items():
    for v, t in e[:10]:
        out("   e.g.", key, v, t)

# ---- 4 and 5 ----
for name, rs in (("main a302e051", B), ("57c698d0", N)):
    for r in rs:
        if isinstance(r[0], str) and (r[0].startswith(("3:", "4:")) or r[0] in ("middle words", "chosen", "chosen NOT whole e.g.")):
            if "pair e.g." in r[1:2]:
                continue
            out(name, *r)
