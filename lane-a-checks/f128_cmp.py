"""BLD-F128's counts (lane A, W-682): main's lines against each setting's lines from f128_run.py.
args: main.jsonl, then name=file.jsonl ...
1. The gap: a customer's name beside a colleague's, whole / partly / not hidden (find) and tagged (tagger), main then now,
   per group and shape, with the texts better and worse than main.
2. Over-hiding: the extra word beside a colleague's name (their own longer name, or an ordinary word) newly hidden by find
   or newly tagged; and any letter of the colleague's own two words newly hidden by find (should be none).
3. Any text where a letter that main hid or tagged is readable now.
Made-up texts only; examples are printed from them."""
import collections, json, sys

def load(p):
    out = {}
    for line in open(p, encoding="utf-8"):
        if not line.startswith("["):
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

def state(L, spans, a, b):
    c = covered(spans, a, b)
    return "whole" if L <= c else ("partly" if L & c else "none")

RANK = {"none": 0, "partly": 1, "whole": 2}
COLS = (("find", 5), ("tagger", 6))
main = load(sys.argv[1]); print(f"main: {len(main)} texts", collections.Counter(r[1] for r in main.values()))
for arg in sys.argv[2:]:
    name, path = arg.split("=", 1); v = load(path)
    assert v.keys() == main.keys() and all(v[i][3] == main[i][3] for i in main), f"{name}: not the same texts"
    gap = collections.defaultdict(collections.Counter); gap_ex = collections.defaultdict(list)
    over = collections.defaultdict(collections.Counter); over_ex = collections.defaultdict(list)
    col_hit = collections.Counter(); col_ex = []
    lost = collections.Counter(); lost_words = collections.defaultdict(collections.Counter); lost_ex = collections.defaultdict(list)
    for i, m in main.items():
        x, (a, b), grp, cls = m[3], m[4], m[1], m[2]; r = v[i]; L = letters(x, a, b)
        for k, c in COLS:
            gone = sorted(j for j in covered(m[c], 0, len(x)) - covered(r[c], 0, len(x)) if x[j].isalnum())
            if gone:
                lost[(grp, k)] += 1
                runs, cur = [], [gone[0]]
                for j in gone[1:]:
                    (cur.append(j) if j == cur[-1] + 1 else (runs.append(cur), cur := [j]))
                runs.append(cur); lost_words[k].update(x[q[0] : q[-1] + 1] for q in runs)
                if len(lost_ex[k]) < 4:
                    lost_ex[k].append((x, [x[s:e] for s, e in m[c]], [x[s:e] for s, e in r[c]]))
        if grp in ("colleague", "gap3"):
            shape = cls.split("|")[1].split(":")[0]
            for k, c in COLS:
                sm, sv = state(L, m[c], a, b), state(L, r[c], a, b)
                for key in ((grp, k, cls), (grp, k, shape), (grp, k, "all")):
                    gap[key][f"main {sm}"] += 1; gap[key][f"now {sv}"] += 1
                    gap[key]["better"] += RANK[sv] > RANK[sm]; gap[key]["worse"] += RANK[sv] < RANK[sm]
                if sm != sv and len(gap_ex[(grp, k, RANK[sv] > RANK[sm])]) < 3:
                    gap_ex[(grp, k, RANK[sv] > RANK[sm])].append((x, [x[s:e] for s, e in m[c]], [x[s:e] for s, e in r[c]]))
        elif grp in ("longer", "ordinary"):
            ka, kb = m[7]; K = letters(x, ka, kb); kind = cls.split("|")[0]; shape = cls.split("|")[1]
            detail = "no detail" if "on leave" in shape else "detail"
            for k, c in COLS:
                hm, hv = bool(covered(m[c], a, b) & L), bool(covered(r[c], a, b) & L)
                for key in ((grp, k, kind, detail), (grp, k, "all", detail)):
                    over[key]["texts"] += 1; over[key]["main"] += hm; over[key]["new"] += hv and not hm; over[key]["gone"] += hm and not hv
                if hv and not hm and len(over_ex[(grp, k)]) < 6 and (len(over_ex[(grp, k)]) < 2 or kind not in {e[0] for e in over_ex[(grp, k)]}):
                    over_ex[(grp, k)].append((kind, x, [x[s:e] for s, e in r[c]]))
            newk = (covered(r[5], ka, kb) - covered(m[5], ka, kb)) & K
            if newk:
                col_hit[grp] += 1
                if len(col_ex) < 4:
                    col_ex.append((x, [x[s:e] for s, e in m[5]], [x[s:e] for s, e in r[5]]))
    print(f"\n===== {name}")
    print("1. a customer's name beside a colleague's: whole / partly / not hidden, main -> now; better, worse than main")
    for grp in ("colleague", "gap3"):
        for k, _ in COLS:
            for key in sorted((kk for kk in gap if kk[0] == grp and kk[1] == k and "|" not in kk[2])):
                g = gap[key]
                print(f"   {grp:9s} {k:6s} {key[2]:8s} main {g['main whole']:4d}/{g['main partly']:3d}/{g['main none']:4d} -> now {g['now whole']:4d}/{g['now partly']:3d}/{g['now none']:4d} | better {g['better']:4d} worse {g['worse']:3d}")
            for key in sorted((kk for kk in gap if kk[0] == grp and kk[1] == k and "|" in kk[2])):
                g = gap[key]
                if g["main none"] or g["now none"] or g["better"] or g["worse"]:
                    print(f"      {key[2][:78]:78s} main {g['main whole']:3d}/{g['main partly']:2d}/{g['main none']:3d} -> now {g['now whole']:3d}/{g['now partly']:2d}/{g['now none']:3d}")
    for (grp, k, better), rows in sorted(gap_ex.items()):
        for x, a_, b_ in rows:
            print(f"   {'better' if better else 'WORSE '} {grp} {k}: {x!r}\n        main {a_} -> now {b_}")
    print("2. over-hiding: the word beside a colleague's name newly hidden (find) or newly tagged (tagger), of texts; main had it already")
    for key in sorted(over):
        o = over[key]
        print(f"   {key[0]:8s} {key[1]:6s} {key[2]:28s} {key[3]:9s} new {o['new']:4d} of {o['texts']:4d} (main had {o['main']:4d}, now not {o['gone']})")
    for (grp, k), rows in sorted(over_ex.items()):
        for kind, x, now in rows:
            print(f"   e.g. {grp} {k} [{kind}]: {x!r} -> {now}")
    print(f"   a letter of the colleague's own two words newly hidden by find: {dict(col_hit)}")
    for x, a_, b_ in col_ex:
        print(f"   colleague hit: {x!r}\n        main {a_} -> now {b_}")
    print(f"3. a letter main hid or tagged is readable now: {dict(lost)}")
    for k, _ in COLS:
        print(f"   {k}, the words that came out: {dict(lost_words[k].most_common(12))}")
        for x, a_, b_ in lost_ex[k]:
            print(f"   {k}: {x!r}\n        main {a_} -> now {b_}")
