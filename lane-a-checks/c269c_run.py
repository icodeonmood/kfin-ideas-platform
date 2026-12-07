"""Lane A's counts for BLD-C269 part 2, limit (c) (lane C's 3a199e8e on c/same-text-2): a name only the rules found is cut
against `theirs` at the next save and where it is carried, as part 1's first save cuts it; what someone chose to hide
(`everywhere`) is not. One JSON line per text of c269_run.py's corpus (seed 2690):
  [id, group, class, n1 (the first save), n2 (the next save: `known` from n1, as core.known_values), n3 (n1's values carried
   into the same words, as core.carried_values)]
Then the chosen values: in every colleague's and client's labelled name, a value inside it (the whole name, its last word,
and for a client the person's name in it) given to the next save four ways: a find of the rules with no `everywhere` (cut),
the same with `everywhere` (the desk's row stored before BLD-C267, "Hide it"), a find of the desk ("reviewer"), and carried
with `everywhere`. Made-up names only. args: worker dir"""
import collections, json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "c269_run.py"), encoding="utf-8").read()
worker = os.path.abspath(sys.argv[1])
sys.argv = [sys.argv[0], worker, "2690", "corpus"]
ns: dict = {"__name__": "c269_corpus"}
exec(compile(src[: src.index('if mode == "dry":')], "c269_run.py", "exec"), ns)  # the corpus, the directory, `read`
H, texts, DIR, read, next_known, sp, CLIENT_PERSON = (ns[k] for k in ("H", "texts", "DIR", "read", "next_known", "sp", "CLIENT_PERSON"))
out = lambda *a: print(json.dumps(a, ensure_ascii=False), flush=True)  # noqa: E731


def find(x, **k):
    return H.find(None, x, gatekeeper=False, directory=DIR, **k)


def letters(x, a, b):
    return {i for i in range(a, b) if x[i].isalnum()}


def cover(x, fs):
    return {i for f in fs for i in range(f.start, f.end) if x[i].isalnum()}


HAS = "everywhere" in __import__("inspect").signature(H.find).parameters  # fc9837fc has no `everywhere`: no chosen part
out("find has everywhere", HAS)
chosen = collections.defaultdict(collections.Counter)
chosen_ex = collections.defaultdict(list)
for i, (grp, cls, x, labels) in enumerate(texts):
    n1 = read(x, DIR)
    k = next_known(n1)
    n2 = read(x, DIR, k)
    n3 = find(x, carried=k)
    out(i, grp, cls, sp(n1), sp(n2), sp(n3))
    for lab, a, b in labels if HAS else ():
        if lab not in ("colleague", "client"):
            continue
        name = x[a:b]
        values = [("whole name", name), ("its last word", name.split()[-1])]
        values += [("the person in it", p) for p in CLIENT_PERSON if p in name] if lab == "client" else []
        for what, v in values:
            L = set().union(*(letters(x, s, e) for s, e in H.value_places(x, v) if a <= s and e <= b)) if v else set()
            if not L:
                continue
            for how, kw in (
                ("rules' find, nobody chose it (cut)", {"known": {v: ("name", "patterns")}}),
                ("rules' find, chosen (everywhere)", {"known": {v: ("name", "patterns")}, "everywhere": (v,)}),
                ("the desk's find (reviewer)", {"known": {v: ("name", "reviewer")}}),
                ("carried, chosen (everywhere)", {"carried": {v: ("name", "patterns")}, "everywhere": (v,)}),
            ):
                c = cover(x, find(x, **kw))
                st = "whole" if L <= c else ("partly" if L & c else "none")
                chosen[(lab, what, how)][st] += 1
                if st != "whole" and "(cut)" not in how and len(chosen_ex[(lab, what, how)]) < 3:
                    chosen_ex[(lab, what, how)].append((x, v))
for key, c in sorted(chosen.items()):
    out("chosen", *key, dict(c))
    for e in chosen_ex[key]:
        out("chosen NOT whole e.g.", *key, *e)
