"""BLD-C278: processor time for hide/files.py's _placed on a sheet where the assistant named a customer and a phone on every row, as a file is
read, and once more with what it placed. Prints a hash of the places, so two builds can be compared. Made-up names and numbers only.
Usage: place_cpu.py <worker dir> <tables dir> <rows>..."""
import hashlib, os, random, sys, time
root, tabs, *ns = sys.argv[1:]; os.environ["APP_ENV"] = "test"; sys.path.insert(0, root); os.chdir(root)
from hide import files as F
rnd = random.Random(10180)
rd = lambda f: [w for w in open(f"{tabs}/{f}", encoding="utf-8").read().split("\n") if w and not w.startswith("#")]
G, L = rd("given.txt") + rd("given_more.txt"), rd("surnames.txt") + rd("surnames_more.txt")
for n in map(int, ns):
    rows = [(f"{rnd.choice(G)} {rnd.choice(L)}".title(), str(rnd.randrange(6 * 10**9, 10**10))) for _ in range(n)]
    text = "\n".join(f"{a}\t{p}\tfolio {rnd.randrange(10**6, 10**7)}/{rnd.randrange(10, 99)}" for a, p in rows)
    named = {**{a: "name" for a, _ in rows}, **{p: "phone" for _, p in rows}}
    t0 = time.process_time(); gate = F._placed(text, named); t1 = time.process_time()
    again = F._placed(text, {f.value: f.kind for f in gate.finds}); t2 = time.process_time()
    h = hashlib.md5(repr([(f.start, f.end, f.kind, f.value) for f in gate.finds]).encode()).hexdigest()[:12]
    print(f"{n:6d} rows, {len(named):6d} values named | placed {t1 - t0:7.2f} s | again {t2 - t1:7.2f} s | {len(gate.finds)} places | same again: {again.finds == gate.finds} | {h}", flush=True)
