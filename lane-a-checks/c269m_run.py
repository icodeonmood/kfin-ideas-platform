"""Lane A, for lane C's C269 part 2 counts on its merged tip (c/same-text-2 57c698d0 = main a302e051 + part 2 (c) + T2,
lane E's W-755/W-757), on ONE build: the worker dir given. Run it on 57c698d0 and on main a302e051, then `c269m_cmp.py`
compares the two outputs. The same reads as lane A's runs 47907022978 (limit (c)) and 47912638575 (T2), same seeds:
1. Every text of c269_run.py's corpus (seed 2690): [i, group, class, text, labels, n1 (first save), n2 (next save: `known`
   from n1 with `names_in`, as `core.known_values`), n3 (n1's values carried, as `core.carried_values`)].
2. `names_in` of every name only the rules found in a first save, and this build's `_tails` of it (none on main).
3. The 300 made-up pairs of lane A's T2 price (seed 2690 draws) and 4. the given-name middles (seed 2691): text B read from
   text A as its next save, carried, and chosen (Show it, then Hide it: `known` + `everywhere`; main has no `everywhere`,
   so there `known` alone, which main looks for in every name).
5. On a build with `everywhere`: limit (c)'s chosen cases in every colleague's and client's labelled name (run 47907022978).
Made-up names and words only. args: worker dir"""
import collections, inspect, json, os, random, sys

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
EVERY = "everywhere" in inspect.signature(H.find).parameters
out("build", os.path.relpath(H.__file__, worker), "has _tails", HAS_TAILS, "has everywhere", EVERY, "texts", len(texts))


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
out("tails", {v: new_tails(v) for v in names_of})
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
                ("chosen (Show it, then Hide it)", find(x, d2, known={**k, **dict.fromkeys(chosen, ("name", "patterns"))}, **({"everywhere": chosen} if EVERY else {}))),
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


# ---- 5. limit (c)'s chosen cases (lane A's c269c_run.py, run 47907022978), on a build with `everywhere` ----
if EVERY:
    CLIENT_PERSON = ns["CLIENT_PERSON"]
    chosen_c = collections.defaultdict(collections.Counter)
    chosen_ex = collections.defaultdict(list)
    for grp, cls, x, labels in texts:
        for lab, a, b in labels:
            if lab not in ("colleague", "client"):
                continue
            name = x[a:b]
            values = [("whole name", name), ("its last word", name.split()[-1])]
            values += [("the person in it", p) for p in CLIENT_PERSON if p in name] if lab == "client" else []
            for what, v in values:
                L = set().union(*(letters(x, s_, e_) for s_, e_ in H.value_places(x, v) if a <= s_ and e_ <= b)) if v else set()
                if not L:
                    continue
                for how, kw in (
                    ("rules' find, nobody chose it (cut)", {"known": {v: ("name", "patterns")}}),
                    ("rules' find, chosen (everywhere)", {"known": {v: ("name", "patterns")}, "everywhere": (v,)}),
                    ("the desk's find (reviewer)", {"known": {v: ("name", "reviewer")}}),
                    ("carried, chosen (everywhere)", {"carried": {v: ("name", "patterns")}, "everywhere": (v,)}),
                ):
                    st = state(L, cover(x, find(x, DIR, **kw)))
                    chosen_c[(lab, what, how)][st] += 1
                    if st != "whole" and "(cut)" not in how and len(chosen_ex[(lab, what, how)]) < 3:
                        chosen_ex[(lab, what, how)].append((x, v))
    for key, c in sorted(chosen_c.items()):
        out("chosen", *key, dict(c))
        for e in chosen_ex[key]:
            out("chosen NOT whole e.g.", *key, *e)
