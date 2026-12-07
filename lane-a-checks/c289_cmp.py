"""Lane A: BLD-C289 places, text for text. args: base corpus.jsonl (c289_run.py on fc9837fc), new corpus.jsonl (24606d10),
base sheets.jsonl, new sheets.jsonl. Every find [start, end, kind, value, found_by, carried] and every masked copy must be
the same on both builds."""
import json, sys

NAMES = ["first save", "next save", "carried", "next save, 40 more values", "copy: first save", "copy: next save", "copy: carried",
         "copy: next save, 40 more values"]  # fmt: skip


def lines(p):
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.startswith("[")]


base = {r[0]: r for r in lines(sys.argv[1]) if isinstance(r[0], int)}
new = {r[0]: r for r in lines(sys.argv[2]) if isinstance(r[0], int)}
pools = [next(r[1] for r in lines(p) if r[0] == "values hidden in the corpus' first saves") for p in sys.argv[1:3]]
print(json.dumps(["texts", len(base), len(new), "values in the pool", pools]))
assert base.keys() == new.keys(), "not the same texts"
diff = {n: [] for n in NAMES}
for i in sorted(base):
    for j, name in enumerate(NAMES, start=1):
        if base[i][j] != new[i][j]:
            diff[name].append(i)
for name in NAMES:
    print(json.dumps([name, "texts that differ", len(diff[name]), diff[name][:10]]))
    for i in diff[name][:3]:
        j = NAMES.index(name) + 1
        print(json.dumps(["   e.g.", i, "fc9837fc", base[i][j], "24606d10", new[i][j]], ensure_ascii=False))
print(json.dumps(["finds compared", sum(len(base[i][j]) for i in base for j in range(1, 5))]))

sb = {r[1]: r for r in lines(sys.argv[3]) if r[0] == "sheet"}
sn = {r[1]: r for r in lines(sys.argv[4]) if r[0] == "sheet"}
for label in sb:
    b, n = sb[label], sn.get(label)
    if n is None:
        print(json.dumps(["sheet", label, "not read on 24606d10"]))
        continue
    same = b[8:] == n[8:]
    print(json.dumps(["sheet", label, "chars", b[2], "first save s", b[4], "->", n[4], "next save s", b[6], "->", n[6],
                      "finds", b[8:10], "same finds and copy" if same else "DIFFERENT", b[10:], n[10:]]))  # fmt: skip
