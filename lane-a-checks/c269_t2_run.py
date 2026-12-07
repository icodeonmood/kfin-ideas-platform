"""Lane A, for lane C's item 175 counts (BLD-C269 part 2, T2 in `names_in`, lane E's W-736/W-740), on ONE build: the worker
dir given. Run it on 3a199e8e (before T2) and on cece956f (T2), then `c269_t2_cmp.py` compares the two outputs.
1. Every text of c269_run.py's corpus (seed 2690): [i, group, class, text, labels, n1 (first save), n2 (next save: `known`
   from n1 with `names_in`, as `core.known_values`), n3 (n1's values carried, as `core.carried_values`)].
2. The tails: for each name only the rules found in a first save, the tail this build's `names_in` gives (`_tails`, from the
   LAST given name) beside the one lane A priced (from the FIRST given name, two words or more): the same, only the old
   reading (two-person tails), only the new.
3. The 300 made-up pairs of lane A's T2 price (same draws): text A, a three-word customer "G M S" beside a detail, M a middle
   word our given-name table lacks; text B says the tail "M S" (the gain) or holds someone else whose name ends with it
   (the price). Text B read three ways from text A: its next save (`known`), carried (`carried`), and after the person's
   Show it then Hide it on the customer's name (chosen: `known` + `everywhere` = the name and its `names_in`, as
   `core.chosen_values`, BLD-C264/C279/C287).
4. The same pairs with the middle words our given-name table HAS (Mohan, Prasad...): what `names_in` gives there already,
   before T2 ("Mohan Sharma" from the last given name on), on its own draws (seed 2691), so the first set's draws stay.
Made-up names and words only. args: worker dir"""
import collections, json, os, random, sys

here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "c269_run.py"), encoding="utf-8").read()
worker = os.path.abspath(sys.argv[1])
sys.argv = [sys.argv[0], worker, "2690", "corpus"]
ns: dict = {"__name__": "c269_corpus"}
exec(compile(src[: src.index('if mode == "dry":')], "c269_run.py", "exec"), ns)  # the corpus, the directory, `read`
H, D, texts, DIR, read, next_known, sp, rnd, cap = (ns[k] for k in ("H", "D", "texts", "DIR", "read", "next_known", "sp", "rnd", "cap"))
G1, STAFF, CLIENTS, terms, DETAIL = (ns[k] for k in ("G1", "STAFF", "CLIENTS", "terms", "DETAIL"))
out = lambda *a: print(json.dumps(a, ensure_ascii=False), flush=True)  # noqa: E731
assert os.path.abspath(H.__file__).startswith(worker), (H.__file__, worker)
given, surnames = D._lexicon()
if os.environ.get("A_SMOKE"):  # a quick local look only; CI reads everything
    texts = texts[:: max(1, len(texts) // 60)]
HAS_TAILS = hasattr(H, "_tails")
out("build", os.path.relpath(H.__file__, worker), "has _tails", HAS_TAILS, "texts", len(texts))


def find(x, d, **k):
    return H.find(None, x, gatekeeper=False, directory=d, **k)


def old_tails(value):  # lane A's priced reading: after the FIRST given name, two words or more, the last a known surname
    res = []
    for tokens, g, s in H._table_words(value):
        if len(tokens) < 3:
            continue
        firsts = [i for i, t in enumerate(tokens) if t[2] in g]
        if not firsts or tokens[-1][2] not in s:
            continue
        rest = tokens[firsts[0] + 1 :]
        if len(rest) >= 2:
            res.append(value[rest[0][0] : rest[-1][1]])
    return res


def new_tails(value):
    return H._tails(value) if HAS_TAILS else []


def cover(x, fs):
    return {i for f in fs for i in range(f.start, f.end) if x[i].isalnum()}


def letters(x, a, b):
    return {i for i in range(a, b) if x[i].isalnum()}


def state(L, cov):
    return "whole" if L <= cov else ("partly" if L & cov else "none")


# ---- 1 and 2 ----
names_of: dict[str, list[str]] = {}  # every name only the rules found -> this build's `names_in` of it
old_of: dict[str, list[str]] = {}  # -> the tails of lane A's priced reading (from the first given name)
for i, (grp, cls, x, labels) in enumerate(texts):
    n1 = read(x, DIR)
    k = next_known(n1)
    n2 = read(x, DIR, k)
    n3 = find(x, DIR, carried=k)
    out(i, grp, cls, x, labels, sp(n1), sp(n2), sp(n3))
    for f in n1:
        if (f.kind, f.found_by) == ("name", "patterns") and f.value not in names_of:
            names_of[f.value] = H.names_in(f.value)
            old_of[f.value] = old_tails(f.value)
out("names only the rules found", len(names_of))
out("names_in", names_of)
out("old tails", old_of)
# ---- 3 and 4: made-up pairs ----
MIDDLE = ["Kumar", "Devi", "Prasad", "Lal", "Chand", "Nath", "Bhai", "Ben", "Bai", "Rani", "Kumari", "Singh", "Ram", "Mohan",
          "Kant", "Dutt", "Raj", "Shankar", "Narayan", "Krishna", "Sai", "Babu", "Venkata", "Bala", "Kishore", "Prakash"]
MID = [m for m in MIDDLE if m.casefold() not in given]
GIVEN_MID = [m for m in MIDDLE if m not in MID]
out("middle words", len(MIDDLE), "not in the given-name table", len(MID), MID, "in it", len(GIVEN_MID), GIVEN_MID)
SUR = sorted(w for w in surnames - given if w.isalpha() and w.isascii() and len(w) > 2)
B = [
    ("gain", "the tail alone", lambda t, o: [("tail", t), " wants a refund."]),
    ("gain", "the tail mid-sentence", lambda t, o: ["Please call ", ("tail", t), " back tomorrow."]),
    ("gain", "Mr and the tail", lambda t, o: ["Mr ", ("tail", t), " called again."]),
    ("gain", "the tail in small letters", lambda t, o: ["we spoke to ", ("tail", t.lower()), " today."]),
    ("price", "a colleague on the staff list, same last words", lambda t, o: [("colleague", o[0]), " will call back."]),
    ("price", "a person not in the directory, same last words", lambda t, o: ["RM ", ("person", o[1]), " met the branch."]),
    ("price?", "another person, same last words, no detail", lambda t, o: [("other person", o[2]), " wants a refund."]),
]


def pairs_of(r, mids, label):
    pairs = []
    for _ in range(int(os.environ.get("A_PAIRS", "300"))):
        c = f"{cap(r.choice(G1))} {r.choice(mids)} {cap(r.choice(SUR))}"
        t = c.split(" ", 1)[1]
        others = [f"{cap(r.choice(G1))} {t}" for _ in range(3)]
        pairs.append((c, t, others))
    staff2 = [*STAFF, *(p[2][0] for p in pairs)]
    d2 = D.Directory(employee_names={D.normalise_name(s): f"u-synthetic-{i}" for i, s in enumerate(staff2)}, clients=CLIENTS,
                     never_person=set(terms) | {c.casefold() for c in CLIENTS}).compile()
    res, ex, a_whole, tail_known = collections.defaultdict(collections.Counter), collections.defaultdict(list), collections.Counter(), collections.Counter()
    for j, (c, t, others) in enumerate(pairs):
        a = "".join(p if isinstance(p, str) else p[1] for p in ns["detail"](c, j % len(DETAIL)))
        s = a.index(c)
        fa = read(a, d2)
        a_whole[state(letters(a, s, s + len(c)), cover(a, fa))] += 1
        k = next_known(fa)
        tail_known["the tail is in the next save's known values" if t in k else "the tail is NOT in the known values"] += 1
        names = [f.value for f in fa if (f.kind, f.found_by) == ("name", "patterns")]
        chosen = tuple(dict.fromkeys(v for n in names for v in (n, *H.names_in(n))))
        for kind, shape, make in B:
            x, labs = "", []
            for p in make(t, others):
                if isinstance(p, tuple):
                    labs.append((p[0], len(x), len(x) + len(p[1]))); x += p[1]
                else:
                    x += p
            _, lo, hi = labs[0]
            L = letters(x, lo, hi)
            r = res[(kind, shape)]
            r["pairs"] += 1
            for how, fs in (
                ("next save", read(x, d2, k)),
                ("carried", find(x, d2, carried=k)),
                ("chosen (Show it, then Hide it)", find(x, d2, known={**k, **dict.fromkeys(chosen, ("name", "patterns"))}, everywhere=chosen)),
            ):
                st = state(L, cover(x, fs))
                r[f"{how}: {st}"] += 1
                if kind != "gain" and st != "none" and len(ex[(kind, shape, how)]) < 2:
                    ex[(kind, shape, how)].append((a, x, [x[f.start:f.end] for f in fs]))
    out(label, "text A: the three-word customer beside a detail, hidden", dict(a_whole), dict(tail_known))
    for key, r in res.items():
        out(label, "pairs", *key, dict(r))
    for key, e in ex.items():
        for one in e:
            out(label, "pair e.g.", *key, *one)


pairs_of(rnd, MID, "3: middle word NOT a given name")
pairs_of(random.Random(2691), GIVEN_MID, "4: middle word IS a given name")
