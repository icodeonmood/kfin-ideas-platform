"""Lane A, for lane C's item 175 ask (BLD-C269 part 2, W-727): what a "tail" rule would newly hide. The rule: from a name of
three or more words that the rules hid, also look for the words after its first given name when the last one is a surname we
know ("Kumar Sharma" of "Ravi Kumar Sharma", "Devi Joshi" of "Sunita Devi Joshi"), as `names_in` does for the names it
knows. T2 = only a tail of two words or more; T1 = also a tail of one word (the rule read word for word: "Joshi" of "Ms
Sunita Joshi"). Read by lane C's build (fc9837fc) with `known`, as `core.known_values` reads the next save; carried values
are found the same way (`value_places`).
1. lane A's 9,298 made-up texts of c269_run.py (seed 2690): each text saved, then saved again with and without the tails;
   letters newly hidden, inside a customer's labelled name or not; and the tails the rule makes from what the rules hid.
2. the same texts, with every tail made anywhere in them looked for in every text: where a tail would land if all those
   customers were on one idea.
3. made-up pairs: a three-word customer hidden beside a detail in text A, and text B on the same idea says the tail (the
   gain) or holds somebody else whose name ends with the same words (the price): a colleague on the staff list, a person
   not in the directory, another person with no detail beside.
Made-up names and words only. args: worker dir"""
import collections, json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "c269_run.py"), encoding="utf-8").read()
worker = os.path.abspath(sys.argv[1])
sys.argv = [sys.argv[0], worker, "2690", "corpus"]
ns: dict = {"__name__": "c269_corpus"}
exec(compile(src[: src.index('if mode == "dry":')], "c269_run.py", "exec"), ns)  # the corpus, the directory, `read`
H, D, texts, DIR, read, next_known, rnd, cap = (ns[k] for k in ("H", "D", "texts", "DIR", "read", "next_known", "rnd", "cap"))
G1, S1, STAFF, CLIENTS, terms, DETAIL = (ns[k] for k in ("G1", "S1", "STAFF", "CLIENTS", "terms", "DETAIL"))
given, surnames = D._lexicon()
CUSTOMER = {"first", "again", "other customer", "first name alone"}


def tails(value, least):
    out = []
    for tokens, g, s in H._table_words(value):
        if len(tokens) < 3:
            continue
        firsts = [i for i, t in enumerate(tokens) if t[2] in g]
        if not firsts or tokens[-1][2] not in s:
            continue
        rest = tokens[firsts[0] + 1 :]
        if len(rest) >= least:
            out.append(value[rest[0][0] : rest[-1][1]])
    return out


def made(found, known, least):
    return {t: ("name", "patterns") for f in found if (f.kind, f.found_by) == ("name", "patterns")
            for t in tails(f.value, least) if t not in known}  # fmt: skip


def cover(x, fs):
    return {i for f in fs for i in range(f.start, f.end) if x[i].isalnum()}


def letters(x, a, b):
    return {i for i in range(a, b) if x[i].isalnum()}


def state(L, cov):
    return "whole" if L <= cov else ("partly" if L & cov else "none")


out = lambda *a: print(json.dumps(a, ensure_ascii=False), flush=True)  # noqa: E731
out("tables", len(given), len(surnames), "texts", len(texts))

# ---- 1 and 2 ----
made_by = {1: collections.Counter(), 2: collections.Counter()}
made_ex = {1: [], 2: []}
new = {1: collections.Counter(), 2: collections.Counter()}
new_ex = {1: [], 2: []}
changed = {1: collections.Counter(), 2: collections.Counter()}
every = {1: {}, 2: {}}
for grp, cls, x, labels in texts:
    n1 = read(x, DIR)
    k = next_known(n1)
    base = None
    for least in (1, 2):
        extra = made(n1, k, least)
        for t in extra:
            made_by[least][(grp, cls.split("|")[0])] += 1
            every[least].setdefault(t, ("name", "patterns"))
            if len(made_ex[least]) < 12:
                made_ex[least].append((x, [f.value for f in n1 if f.kind == "name"], t))
        if not extra:
            continue
        base = base if base is not None else read(x, DIR, k)
        now = read(x, DIR, {**k, **extra})
        cb, cn = cover(x, base), cover(x, now)
        if cb != cn:
            changed[least][grp] += 1
        gained = cn - cb
        for lab, a, b in labels:
            L = letters(x, a, b) & gained
            if L:
                new[least][("customer" if lab in CUSTOMER else "NOT a customer", lab, grp)] += 1
                if lab not in CUSTOMER and len(new_ex[least]) < 10:
                    new_ex[least].append((x, [x[f.start:f.end] for f in base], [x[f.start:f.end] for f in now]))
        labelled = set().union(*(set(range(a, b)) for _, a, b in labels)) if labels else set()
        if gained - labelled:
            new[least][("outside every label", "", grp)] += 1
for least in (2, 1):
    out(f"T{least}: tails made from what the rules hid, by group and class", sorted(made_by[least].items()))
    out(f"T{least}: different tails", len(every[least]))
    for e in made_ex[least]:
        out(f"T{least} tail e.g.", *e)
    out(f"T{least}: texts whose next save changes", dict(changed[least]))
    out(f"T{least}: labelled spans with a letter newly hidden", sorted(new[least].items()))
    for e in new_ex[least]:
        out(f"T{least} NOT a customer e.g.", *e)

for least in (2, 1):  # 2: every tail looked for in every text (as if all these customers shared one idea)
    hit, hit_ex = collections.Counter(), []
    for grp, cls, x, labels in texts:
        fs = H.known_finds(x, every[least])
        if not fs:
            continue
        cov = cover(x, fs)
        for lab, a, b in labels:
            if letters(x, a, b) & cov:
                hit[("customer" if lab in CUSTOMER else "NOT a customer", lab, grp)] += 1
                if lab not in CUSTOMER and len(hit_ex) < 8:
                    hit_ex.append((x, [x[f.start:f.end] for f in fs]))
    out(f"T{least}, every tail in every text: labelled spans a tail lands on", sorted(hit.items()))
    for e in hit_ex:
        out(f"T{least} every-text e.g.", *e)

# ---- 3: made-up pairs ----
MIDDLE = ["Kumar", "Devi", "Prasad", "Lal", "Chand", "Nath", "Bhai", "Ben", "Bai", "Rani", "Kumari", "Singh", "Ram", "Mohan",
          "Kant", "Dutt", "Raj", "Shankar", "Narayan", "Krishna", "Sai", "Babu", "Venkata", "Bala", "Kishore", "Prakash"]
MID = [m for m in MIDDLE if m.casefold() not in given]
out("middle words not in the given-name table (used)", MID, "in it (left out)", [m for m in MIDDLE if m not in MID])
SUR = sorted(w for w in surnames - given if w.isalpha() and w.isascii() and len(w) > 2)
pairs = []
for i in range(300):
    c = f"{cap(rnd.choice(G1))} {rnd.choice(MID)} {cap(rnd.choice(SUR))}"
    t = c.split(" ", 1)[1]
    others = [f"{cap(rnd.choice(G1))} {t}" for _ in range(3)]
    pairs.append((c, t, others))
staff2 = [*STAFF, *(p[2][0] for p in pairs)]
DIR2 = D.Directory(employee_names={D.normalise_name(s): f"u-synthetic-{i}" for i, s in enumerate(staff2)}, clients=CLIENTS,
                   never_person=set(terms) | {c.casefold() for c in CLIENTS}).compile()
B = [
    ("gain", "the tail alone", lambda t, o: [("tail", t), " wants a refund."]),
    ("gain", "the tail mid-sentence", lambda t, o: ["Please call ", ("tail", t), " back tomorrow."]),
    ("gain", "Mr and the tail", lambda t, o: ["Mr ", ("tail", t), " called again."]),
    ("gain", "the tail in small letters", lambda t, o: ["we spoke to ", ("tail", t.lower()), " today."]),
    ("price", "a colleague on the staff list, same last words", lambda t, o: [("colleague", o[0]), " will call back."]),
    ("price", "a person not in the directory, same last words", lambda t, o: ["RM ", ("person", o[1]), " met the branch."]),
    ("price?", "another person, same last words, no detail", lambda t, o: [("other person", o[2]), " wants a refund."]),
]
res, ex, a_whole = collections.defaultdict(collections.Counter), collections.defaultdict(list), collections.Counter()
for j, (c, t, others) in enumerate(pairs):
    a = "".join(p if isinstance(p, str) else p[1] for p in ns["detail"](c, j % len(DETAIL)))
    s = a.index(c)
    fa = read(a, DIR2)
    a_whole[state(letters(a, s, s + len(c)), cover(a, fa))] += 1
    k = next_known(fa)
    extra = made(fa, k, 2)
    for kind, shape, make in B:
        x, labs = "", []
        for p in make(t, others):
            if isinstance(p, tuple):
                labs.append((p[0], len(x), len(x) + len(p[1]))); x += p[1]
            else:
                x += p
        _, lo, hi = labs[0]
        L = letters(x, lo, hi)
        before, after = read(x, DIR2, k), read(x, DIR2, {**k, **extra})
        r = res[(kind, shape)]
        r["pairs"] += 1; r[f"before {state(L, cover(x, before))}"] += 1; r[f"with T2 {state(L, cover(x, after))}"] += 1
        if cover(x, after) != cover(x, before) and len(ex[(kind, shape)]) < 2:
            ex[(kind, shape)].append((a, x, [x[f.start:f.end] for f in before], [x[f.start:f.end] for f in after]))
out("text A: the three-word customer beside a detail, hidden", dict(a_whole))
for key, r in res.items():
    out("pairs", *key, dict(r))
    for e in ex[key]:
        out("pair e.g.", *key, *e)
