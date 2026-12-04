import json
import sys

old, new = ([json.loads(x) for x in open(p, encoding="utf-8")] for p in sys.argv[1:3])
VALUES = ["Murugan", "Selvam", "Rathika", "Kolluri", "Dipali", "Raxqzv", "Gomathi", "Pandey", "Dhruv", "1234567/89", "7654321/12", "१२३४५६७/८९"]
count = lambda text, v: text.lower().count(v.lower())  # noqa: E731
assert len(old) == len(new)
less, more, steps, parted, examples = 0, 0, 0, 0, []
for a, b in zip(old, new, strict=True):
    for i, (x, y) in enumerate(zip(a["steps"], b["steps"], strict=True)):
        assert (x["op"], x["slot"], x["text"]) == (y["op"], y["slot"], y["text"])
        steps += 1
        if (x["op"] in ("desk", "hide") and x["did"] and not y["did"]) or (x["op"] == "show" and y["did"] and not x["did"]):
            parted += 1  # one side had nothing to press on ("Show it" on what only one had hidden too): no longer one story
            examples.append(("parted", a["case"], i))
            break
        bad = [
            (k, v)
            for k, t in [*x["seen"].items(), ("title", x["title"])]
            for v in VALUES
            if count(y["seen"].get(k, y["title"]) if k != "title" else y["title"], v) > count(t, v)
        ]
        if bad:
            less += 1
            examples.append((bad, a["case"], i))
            break
        more += x["seen"] != y["seen"]
print(f"{len(old)} stories, {steps} presses compared | a press where something is LESS hidden after: {less} stories")
print(f"presses where more is hidden: {more} | stories that parted (a press had nothing left to act on): {parted}")
for label, rows in (("before", old), ("after", new)):
    lost = []
    for r in rows:
        for x, y in zip(r["steps"], r["steps"][1:], strict=False):
            if y["op"] in ("hide", "desk"):
                continue
            own = y["slot"] if y["op"] in ("save", "recheck") else ""
            gone = [p for p in x["shown"] if p[0] != own and x["shown"].count(p) > y["shown"].count(p)]
            if gone:
                lost.append((r["case"], y["op"], y["slot"], gone))
    print(f"{label}: a shown place hidden again by a press that is no hide and not on that text: {len(lost)} {lost[:6]}")
    for case, op, slot, gone in lost[:6]:
        print(f"  == {label}, case {case}: {op} {slot} took {gone}")
        prev: dict = {}
        for k, t in enumerate(rows[case]["steps"]):
            print(f"   {k} {t['op']:8}{t['slot']:7}{t['value']:14} did {t['did']!s:5} {t['text'] if t['op'] in ('save', 'title') else ''} {t['err']}")
            for s, c in t["seen"].items():
                if prev.get(s) != c:
                    print(f"        {s:7} {c}")
            prev = t["seen"]
            print(f"        shown: {t['shown']}")
            if any(p[0] in [g[0] for g in gone] for p in gone) and (op, slot) == (t["op"], t["slot"]) and k and all(
                rows[case]["steps"][k - 1]["shown"].count(g) > t["shown"].count(g) for g in gone
            ):
                break
    texts = sum(len(r["same_again"]) for r in rows)
    print(f"{label}: saved again word for word, a different copy: {sum(not v for r in rows for v in r['same_again'].values())} of {texts}")
    two = [(r, s, *v) for r in rows for s, v in r["twice"].items()]
    moved = [(r, s, r["rounds"][0][s], r["rounds"][1][s]) for r in rows for s in r["rounds"][0]]
    for what, all_ in (("saved twice running, a different copy", two), ("a second full round, a different copy", moved)):
        off = [x for x in all_ if x[2] != x[3]]
        print(f"{label}: {what}: {len(off)} of {len(all_)}")
        for r, s, x, y in off[:6]:
            print(f"    case {r['case']} {s} typed {r['steps'][-1]['typed'][s]!r}\n      first  {x}\n      second {y}")
            print("      before that:", [(t["op"], t["slot"], t["value"], t["did"]) for t in r["steps"]])
for bad, case, i in [e for e in examples if e[0] != "parted"][:12] + [e for e in examples if e[0] == "parted"][:8]:
    print("\n====", bad, "case", case)
    for x, y in zip(old[case]["steps"][: i + 1], new[case]["steps"][: i + 1], strict=True):
        print(f"  {x['op']:8}{x['slot']:7}{x['value']:14} did {x['did']!s:5}/{y['did']!s:5} {x['text'] if x['op'] in ('save', 'title') else ''} {y['err']}")
    x, y = old[case]["steps"][i], new[case]["steps"][i]
    for k in x["seen"]:
        print(f"    {k:7} before: {x['seen'][k]}\n            after:  {y['seen'][k]}")
    print(f"    title   before: {x['title']}\n            after:  {y['title']}")
