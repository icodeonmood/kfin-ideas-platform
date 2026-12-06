"""BLD-C274: how long the same person's next text takes when many names are carried: four customers in a row to a line, with a number. Usage: <worker dir> <tables dir (the new code's pii/names)>"""
import os, random, sys, time
root, tabs = sys.argv[1:3]; os.environ["APP_ENV"] = "test"; sys.path.insert(0, root); os.chdir(root)
from hide import detect as H
from pii import detect as D
P = D.Directory(employee_names={}, clients={}).compile(); rnd = random.Random(7)
rd = lambda f: [w for w in open(f"{tabs}/{f}", encoding="utf-8").read().split("\n") if w and not w.startswith("#")]
G, S = rd("given_more.txt") + rd("given.txt") * 8, rd("surnames_more.txt") + rd("surnames.txt") * 12
def row():
    p = [(rnd.choice(G), rnd.choice(S)) for _ in range(4)]
    return " ".join(f"{a} {b}".title() if rnd.random() < .6 else f"{b} {a}".title() for a, b in p)
H.find(None, "Sunita Joshi 9876543210", gatekeeper=False, directory=P)
for n in (25, 50, 100, 200, 400):
    rows = [row() for _ in range(n)]; sheet = "\n".join(f"{r} {rnd.randrange(6 * 10**9, 10**10)}" for r in rows)
    t0 = time.process_time(); found = H.find(None, sheet, gatekeeper=False, directory=P); t1 = time.process_time()
    c = {}
    for f in found:
        if f.kind == "name":
            for v in ([f.value] if H.in_name_tables(f.value) else []) + H.names_in(f.value): c.setdefault(v, ("name", "patterns"))
    t2 = time.process_time(); short = H.find(None, f"{' '.join(rows[0].split()[:2])} rang again about it.", gatekeeper=False, directory=P, carried=c)
    t3 = time.process_time(); H.find(None, sheet.replace("\n", ". "), gatekeeper=False, directory=P, carried=c); t4 = time.process_time()
    shown = list(c)[::3]; t5 = time.process_time(); [H.names_in(f.value, shown) for f in found if f.kind == "name"]; t6 = time.process_time()
    print(f"{4 * n:5} customers, {len(c):5} names carried | first text {t1 - t0:6.2f} s | what is carried {t2 - t1:6.2f} s | a short next text {t3 - t2:6.3f} s | the same sheet again {t4 - t3:6.2f} s | a third of them shown {t6 - t5:6.2f} s", flush=True)
