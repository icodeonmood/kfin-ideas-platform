"""BLD-C281's counts (lane A): main's lines against each setting's lines from c281_run.py. args: main.jsonl, then name=file.jsonl ...
1. names hidden whole that main leaves partly readable (and the other way: whole on main, not now);
2. ordinary words newly hidden (any letter covered), by class, by shape, by which tables the name word is in, with made-up examples;
3. texts where a find of main is lost or cut shorter, for hide.detect.find and for the tagger (pii.detect.detect) apart.
The held names give counts only."""
import collections, json, sys

def load(p):
    out = {}
    for line in open(p, encoding="utf-8"):
        if not line.startswith("[") or line.startswith('["tables"'):
            continue
        r = json.loads(line); out[r[0]] = r
    return out

def covered(spans, a, b):
    c = set()
    for s, e in spans:
        c.update(range(max(s, a), min(e, b)))
    return c

def letters(x, a, b):
    return {i for i in range(a, b) if x[i].isalnum()}

main = load(sys.argv[1]); print(f"main: {len(main)} texts")
for arg in sys.argv[2:]:
    name, path = arg.split("=", 1); v = load(path)
    assert v.keys() == main.keys() and all(v[i][3] == main[i][3] for i in main), f"{name}: not the same texts"
    whole_new, whole_lost, word_new, word_new_tag, word_n, word_gone = (collections.Counter() for _ in range(6))
    lost = {"find": [], "tagger": []}; ex = collections.defaultdict(list); ex_lost = collections.defaultdict(list)
    for i, m in main.items():
        x, (a, b) = m[3], m[4]; r = v[i]; grp, cls = m[1], m[2]
        for k, col in (("find", 5), ("tagger", 6)):
            short = [s for s in m[col] if not any(t[0] <= s[0] and s[1] <= t[1] for t in r[col])]
            if short:
                lost[k].append(i)
                if not cls.startswith("held") and len(ex_lost[k]) < 4:
                    ex_lost[k].append((x, [x[s:e] for s, e in short], [x[s:e] for s, e in r[col]]))
        L = letters(x, a, b)
        if grp == "name":
            wm, wv = L <= covered(m[5], a, b), L <= covered(r[5], a, b)
            whole_new[cls] += wv and not wm; whole_lost[cls] += wm and not wv
            key = cls.split("|")[0]
            if wv and not wm and key != "held" and len(ex[key]) < 3:
                ex[key].append((x, [x[s:e] for s, e in m[5]], [x[s:e] for s, e in r[5]]))
        else:
            c0 = cls.split("|")[0]; word_n[c0] += 1
            hm, hv = bool(covered(m[5], a, b)), bool(covered(r[5], a, b))
            word_new[cls] += hv and not hm; word_gone[cls] += hm and not hv
            word_new_tag[c0] += bool(covered(r[6], a, b)) and not covered(m[6], a, b)
            if hv and not hm and len(ex[c0]) < 3:
                ex[c0].append((x, [x[s:e] for s, e in r[5]]))
    names_n = collections.Counter(m[2] for m in main.values() if m[1] == "name")
    print(f"\n===== {name}")
    print("1. names hidden whole now, partly readable on main (texts):")
    for cls in sorted(names_n):
        print(f"   {cls:42s} {whole_new[cls]:5d} of {names_n[cls]:5d} | whole on main, not now: {whole_lost[cls]}")
    print(f"   all: {sum(whole_new.values())} of {sum(names_n.values())}; whole on main, not now: {sum(whole_lost.values())}")
    print("2. ordinary words newly hidden (find), by class; then by shape and table; the tagger's count beside:")
    by = collections.defaultdict(collections.Counter)
    for cls, n in word_new.items():
        c0, shape, kind = cls.split("|"); by[c0][f"{shape} / {kind}"] += n
    for c0 in word_n:
        print(f"   {c0:30s} {sum(by[c0].values()):5d} of {word_n[c0]:5d} | tagger {word_new_tag[c0]:5d} | {dict(by[c0])}")
    print(f"   hidden on main and not now: {sum(word_gone.values())}")
    print(f"3. a find of main lost or cut shorter: find {len(lost['find'])} texts, tagger {len(lost['tagger'])} texts")
    for k in ("find", "tagger"):
        for x, gone, now in ex_lost[k]:
            print(f"   {k}: {x!r}\n      main had {gone}, now {now}")
    print("examples (made-up):")
    for key, rows in ex.items():
        for row in rows:
            print(f"   {key}: {row[0]!r} -> {row[-1]}")
