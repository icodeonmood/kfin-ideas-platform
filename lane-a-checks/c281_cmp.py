"""BLD-C281's counts (lane A): main's lines against each setting's lines from c281_run.py. args: main.jsonl, then name=file.jsonl ...
1. names hidden whole that main leaves partly readable (and the other way: whole on main, not now);
2. ordinary words newly hidden (any letter covered), by class, by shape, by which tables the name word is in, with made-up examples;
3. texts where a letter that main hid is readable now (any word, a label like "PAN" too), for hide.detect.find and for the
   tagger (pii.detect.detect) apart, with the words that came out; a find only split in two hides the same letters and is not counted.
The held names give counts only."""
import collections, json, sys

def load(p):
    out = {}
    for line in open(p, encoding="utf-8"):
        if not line.startswith("[") or line.startswith('["tables"'):
            continue
        r = json.loads(line)
        if isinstance(r[0], int):
            out[r[0]] = r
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
    whole_new, whole_lost, word_new, word_new_tag, word_n, word_gone, part_main, part_now = (collections.Counter() for _ in range(8))
    out_words = {"find": collections.Counter(), "tagger": collections.Counter()}
    colg = collections.defaultdict(collections.Counter); col_ex = collections.defaultdict(list)
    state = lambda L, spans, a, b: "whole" if L <= covered(spans, a, b) else ("partly" if L & covered(spans, a, b) else "none")  # noqa: E731
    lost = {"find": [], "tagger": []}; ex = collections.defaultdict(list); ex_lost = collections.defaultdict(list)
    for i, m in main.items():
        x, (a, b) = m[3], m[4]; r = v[i]; grp, cls = m[1], m[2]
        for k, col in (("find", 5), ("tagger", 6)):
            gone = sorted(j for j in covered(m[col], 0, len(x)) - covered(r[col], 0, len(x)) if x[j].isalnum())
            if gone:
                lost[k].append(i); runs, cur = [], [gone[0]]
                for j in gone[1:]:
                    (cur.append(j) if j == cur[-1] + 1 else (runs.append(cur), cur := [j]))
                runs.append(cur); words = [x[c[0] : c[-1] + 1] for c in runs]; out_words[k].update(words)
                if not cls.startswith("held") and len(ex_lost[k]) < 4:
                    ex_lost[k].append((x, words, [x[s:e] for s, e in r[col]]))
        L = letters(x, a, b)
        if grp == "name":
            wm, wv = L <= covered(m[5], a, b), L <= covered(r[5], a, b)
            whole_new[cls] += wv and not wm; whole_lost[cls] += wm and not wv; part_main[cls] += not wm; part_now[cls] += not wv
            key = cls.split("|")[0]
            if wv and not wm and key != "held" and len(ex[key]) < 3:
                ex[key].append((x, [x[s:e] for s, e in m[5]], [x[s:e] for s, e in r[5]]))
        elif grp == "colleague":
            for k, c in (("find", 5), ("tagger", 6)):
                sm, sv = state(L, m[c], a, b), state(L, r[c], a, b); colg[(k, cls)][f"main {sm}"] += 1; colg[(k, cls)][f"now {sv}"] += 1
                if sm != sv and len(col_ex[k]) < 4:
                    col_ex[k].append((x, sm, sv, [x[s:e] for s, e in m[c]], [x[s:e] for s, e in r[c]]))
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
        print(f"   {cls:42s} {names_n[cls]:5d} texts | partly readable: main {part_main[cls]:5d}, now {part_now[cls]:5d} | newly whole {whole_new[cls]:5d} | whole on main, not now {whole_lost[cls]}")
    print(f"   all: {sum(names_n.values())} texts | partly readable: main {sum(part_main.values())}, now {sum(part_now.values())} | newly whole {sum(whole_new.values())} | whole on main, not now {sum(whole_lost.values())}")
    print("2. ordinary words newly hidden (find), by class; then by shape and table; the tagger's count beside:")
    by = collections.defaultdict(collections.Counter)
    for cls, n in word_new.items():
        c0, shape, kind = cls.split("|"); by[c0][f"{shape} / {kind}"] += n
    for c0 in word_n:
        print(f"   {c0:30s} {sum(by[c0].values()):5d} of {word_n[c0]:5d} | tagger {word_new_tag[c0]:5d} | {dict(by[c0])}")
    print(f"   hidden on main and not now: {sum(word_gone.values())}")
    print(f"3. a letter main hid is readable now: find {len(lost['find'])} texts, tagger {len(lost['tagger'])} texts")
    for k in ("find", "tagger"):
        print(f"   {k}, the words that came out: {dict(out_words[k].most_common(12))}")
        for x, gone, now in ex_lost[k]:
            print(f"   {k}: {x!r}\n      readable now {gone}; hidden now {now}")
    print("4. a customer's name beside a colleague's (the customer's name: whole, partly or not hidden), main then now:")
    for k in ("find", "tagger"):
        for (kk, cls), c in sorted(colg.items()):
            if kk == k:
                print(f"   {k:6s} {cls:80s} main w/p/n {c['main whole']:3d}/{c['main partly']:3d}/{c['main none']:3d} | now {c['now whole']:3d}/{c['now partly']:3d}/{c['now none']:3d}")
        for x, sm, sv, a_, b_ in col_ex[k]:
            print(f"   {k} changed: {x!r} main {sm} {a_} -> now {sv} {b_}")
    print("examples (made-up):")
    for key, rows in ex.items():
        for row in rows:
            print(f"   {key}: {row[0]!r} -> {row[-1]}")
