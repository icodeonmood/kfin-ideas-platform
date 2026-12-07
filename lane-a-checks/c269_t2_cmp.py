"""Lane A: item 175 count 1, what T2 newly hides. args: base.jsonl (c269_t2_run.py on 3a199e8e), new.jsonl (on cece956f).
Letters only (alphanumerics), as in the earlier counts. For each save (first, next, carried): texts that changed, letters
newly hidden by kind of labelled span (a customer's, NOT a customer's, outside every label), and letters no longer hidden."""
import collections, json, sys

CUSTOMER = {"first", "again", "other customer", "first name alone"}


def load(p):
    return {r[0]: r for r in (json.loads(x) for x in open(p, encoding="utf-8") if x.startswith("[")) if isinstance(r[0], int)}


base, new = load(sys.argv[1]), load(sys.argv[2])


def tagged(p, tag):
    return next(r[1] for r in (json.loads(x) for x in open(p, encoding="utf-8") if x.startswith("[")) if r[0] == tag)


# 2. What T2 adds to `names_in`, against lane A's priced reading (the tails from the first given name, beyond what
# `names_in` gave on 3a199e8e).
ni_b, ni_n, old = tagged(sys.argv[1], "names_in"), tagged(sys.argv[2], "names_in"), tagged(sys.argv[1], "old tails")
assert ni_b.keys() == ni_n.keys()
added = {v: [t for t in ni_n[v] if t not in ni_b[v]] for v in ni_n}
lost = {v: [t for t in ni_b[v] if t not in ni_n[v]] for v in ni_n}
priced = {v: [t for t in old[v] if t not in ni_b[v]] for v in old}
c2 = collections.Counter()
e2 = collections.defaultdict(list)
for v in ni_n:
    for t in added[v]:
        key = "added by T2, in lane A's price too" if t in priced[v] else "added by T2, NOT in lane A's price"
        c2[key] += 1
        if len(e2[key]) < 8:
            e2[key].append((v, t))
    for t in priced[v]:
        if t not in added[v]:
            c2["in lane A's price, NOT added by T2"] += 1
            if len(e2["in lane A's price, NOT added by T2"]) < 20:
                e2["in lane A's price, NOT added by T2"].append((v, t))
    for t in lost[v]:
        c2["names_in gave on 3a199e8e, NOT on cece956f"] += 1
        e2["names_in gave on 3a199e8e, NOT on cece956f"].append((v, t))
print(json.dumps(["names only the rules found (first saves of the corpus)", len(ni_n)]))
print(json.dumps(["distinct tails added by T2", len({t for v in added for t in added[v]})]))
for key, n in sorted(c2.items()):
    print(json.dumps([key, n], ensure_ascii=False))
    for v, t in e2[key]:
        print(json.dumps(["   e.g.", v, t], ensure_ascii=False))
assert base.keys() == new.keys() and all(base[i][1:5] == new[i][1:5] for i in base), "not the same corpus"


def cov(x, spans):
    return frozenset(j for s, e in spans for j in range(s, e) if x[j].isalnum())


c = collections.defaultdict(collections.Counter)
ex = collections.defaultdict(list)
for i in sorted(base):
    _, grp, cls, x, labels = base[i][:5]
    for k, name in ((5, "first save"), (6, "next save"), (7, "carried")):
        a, b = cov(x, base[i][k]), cov(x, new[i][k])
        if a == b:
            continue
        c[f"{name}: texts changed"][grp] += 1
        for what, diff in (("newly hidden", b - a), ("NO LONGER hidden", a - b)):
            if not diff:
                continue
            hit = False
            for lab, s, e in labels:
                if diff & set(range(s, e)):
                    hit = True
                    key = f"{name}: {what}, in a {'customer' if lab in CUSTOMER else 'NOT-a-customer'} span ({lab})"
                    c[key][f"{grp}|{cls.split('|')[0]}"] += 1
                    if len(ex[key]) < 6:
                        ex[key].append((x, [x[s_:e_] for s_, e_ in base[i][k]], [x[s_:e_] for s_, e_ in new[i][k]]))
            if diff - {j for _, s, e in labels for j in range(s, e)}:
                key = f"{name}: {what}, outside every label"
                c[key][grp] += 1
                if len(ex[key]) < 6:
                    ex[key].append((x, [x[s_:e_] for s_, e_ in base[i][k]], [x[s_:e_] for s_, e_ in new[i][k]]))
print(json.dumps(["texts", len(base)]))
for key in sorted(c):
    print(json.dumps([key, sum(c[key].values()), dict(c[key])], ensure_ascii=False))
    for x, b, n in ex.get(key, []):
        print(json.dumps(["   e.g.", x, "3a199e8e", b, "cece956f", n], ensure_ascii=False))
if not c:
    print(json.dumps(["no text differs at the first save, the next save or where carried"]))
