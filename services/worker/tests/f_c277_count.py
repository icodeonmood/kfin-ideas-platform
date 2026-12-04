"""THROWAWAY, never merged (BLD-C277). Usage: f_c277_count.py r8.jsonl base.jsonl new.jsonl. The same stories three ways:
what others read after each press. Counts the words that show after the change and did not before, and the other way round."""

import json
import re
import sys
from collections import Counter

r8, base, new = ([json.loads(x) for x in open(p, encoding="utf-8")] for p in sys.argv[1:4])
assert len(r8) == len(base) == len(new)
MASK = re.compile(r"[A-Za-z]+(?: [a-z]+)? ••••\S{0,2}")
WORD = re.compile(r"[^\W_]+(?:/[^\W_]+)?")
n: Counter[str] = Counter()
hid: Counter[str] = Counter()  # words C277 hides and neither r8 nor the build before it hid, at a story's last press
ex: dict[str, list[tuple[object, ...]]] = {}


def words(step: dict) -> dict[str, Counter[str]]:
    views = {**step["seen"], "title": step["title"]}
    return {k: Counter(w.casefold() for w in WORD.findall(MASK.sub(" ", t))) for k, t in views.items()}


def note(what: str, *row: object) -> None:
    n[what] += 1
    ex.setdefault(what, []).append(row)


for a, b, c in zip(r8, base, new, strict=True):
    n["stories"] += 1
    seen = {"less than r8": False, "base less than r8": False, "less than base": False, "more than base": False, "more than both": False}
    last = None
    for i, (x, y, z) in enumerate(zip(a["steps"], b["steps"], c["steps"], strict=True)):
        if not (x["did"] == y["did"] == z["did"]):
            n["stories that part"] += 1
            break
        n["presses"] += 1
        wx, wy, wz = words(x), words(y), words(z)
        for k in wx:
            for label, p, q in (("less than r8", wz, wx), ("base less than r8", wy, wx), ("less than base", wz, wy)):
                shows = p[k] - q[k]
                # only what a customer's detail is made of; the rest is r8's masks over "folio", "jaipur" and the like
                real = {w for w in shows if re.search(r"sunita|joshi|farhan|qureshi|kiran|raxqzv|asha|\d{4}|[०-९]{4}", w)}
                if real and not seen[label]:
                    seen[label] = True
                    note(f"stories: {label}", c["case"], i, z["op"], k, sorted(real), "r8:", x["seen"].get(k, x["title"]), "base:", y["seen"].get(k, y["title"]), "new:", z["seen"].get(k, z["title"]))
            if wy[k] - wz[k]:
                n["views with a word hidden, not in base"] += 1
                if not seen["more than base"]:
                    seen["more than base"] = True
                    n["stories: more than base"] += 1
            both = Counter({w: min(m, wx[k][w]) - wz[k][w] for w, m in wy[k].items() if min(m, wx[k][w]) > wz[k][w]})
            if both:
                n["views with a word hidden, in neither r8 nor base"] += 1
                if not seen["more than both"]:
                    seen["more than both"] = True
                    note("stories: more than both", c["case"], i, z["op"], k, dict(both), "typed:", z["typed"].get(k, ""), "r8:", x["seen"].get(k, x["title"]), "base:", y["seen"].get(k, y["title"]), "new:", z["seen"].get(k, z["title"]))
            n["views"] += 1
            n["words"] += sum(wx[k].values())
        last = (x, y, z, wx, wy, wz)
    if last:
        x, y, z, wx, wy, wz = last
        for k in wx:
            n["last: views"] += 1
            n["last: words typed"] += len(WORD.findall(z["typed"].get(k, "")))
            for w in wy[k]:
                more = min(wy[k][w], wx[k][w]) - wz[k][w]
                if more > 0:
                    hid[w] += more
                n["last: words hidden, not in base"] += max(0, wy[k][w] - wz[k][w])
                n["last: words r8 hid, base did not, hidden again"] += max(0, min(wy[k][w] - wx[k][w], wy[k][w] - wz[k][w]))
for k, v in sorted(n.items()):
    print(f"{v:8d}  {k}")
print("last press: words hidden in neither r8 nor base:", sum(hid.values()), dict(hid.most_common(20)))
for label in ("less than r8", "less than base"):
    for row in ex.get(f"stories: {label}", [])[:10]:
        print("\n==", label, *map(str, row), sep="\n    ")
for row in ex.get("stories: more than both", [])[:25]:
    print("\n-- more", *map(str, row), sep="\n    ")
