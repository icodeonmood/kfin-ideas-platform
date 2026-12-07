"""BLD-C274, my own texts: names from the new tables, today's tables and neither, with places, companies, ordinary words, numbers, colleagues and clients, put together at random.
Usage: more_mix.py <worker dir> <tables dir (the new code's pii/names)> <seed> <n>   one JSON line a text: [list, text, hidden, tagged, places of the customers' names]. Compare two with more_cmp.py"""
import json, os, random, sys
root, tabs = sys.argv[1:3]; os.environ["APP_ENV"] = "test"; sys.path.insert(0, root); os.chdir(root)
from hide import detect as H, links as L
from pii import detect as D
rnd = random.Random(int(sys.argv[3])); n = int(sys.argv[4])
rd = lambda f: [w for w in open(f"{tabs}/{f}", encoding="utf-8").read().split("\n") if w and not w.startswith("#")]
GM, SM = rd("given_more.txt"), rd("surnames_more.txt"); tables = sorted(os.listdir(tabs))
G0, S0 = [sorted(x) for x in D._lexicon()] if "more" not in "".join(os.listdir(f"{root}/pii/names")) else [sorted(x) for x in (D._first_lexicon() if hasattr(D, "_first_lexicon") else D._lexicon(core=True))]
STAFF = {"priya verma": "u1", "kanagavel arumugam": "u2", "lalthanga ralte": "u3", "sreeni": "u4"}
CL = ["Sundaram Mutual Fund", "Bajaj", "Birla", "Navi", "Holla Capital", "Canara Robeco"]
def direct(cl, st): return D.Directory(employee_names=dict(STAFF) if st else {}, clients={c: "CLIENT_AMC" for c in cl}, never_person={c.casefold() for c in cl}).compile()
DIRS = {(a, b): direct(CL if a else [], b) for a in (0, 1) for b in (0, 1)}
OLDG = [g for g in G0 if 3 <= len(g) <= 11]; OLDS = [s for s in S0 if 3 <= len(s) <= 11]
def g():
    r = rnd.random(); return rnd.choice(GM) if r < .55 else rnd.choice(OLDG) if r < .85 else rnd.choice(["Raxqzv", "Thimqa", "Olvenu"])
def s():
    r = rnd.random(); return rnd.choice(SM) if r < .55 else rnd.choice(OLDS) if r < .85 else rnd.choice(["Vrontka", "Ilqamba"])
def case(x):
    r = rnd.random(); return x.lower() if r < .12 else x.upper() if r < .18 else " ".join(w[:1].upper() + w[1:] for w in x.split(" "))
def person():
    r = rnd.random()
    x = f"{g()} {s()}" if r < .55 else f"{g()} {g()} {s()}" if r < .68 else g() if r < .8 else f"{rnd.choice('ABKRS')} {s()}" if r < .85 else f"{rnd.choice('ABKRS')}. {rnd.choice('KMNV')}. {s()}" if r < .9 else f"{g()} {s()} {s()}" if r < .96 else f"{g()}-{g()} {s()}"
    x = case(x)
    return rnd.choice(["Mr. ", "Mrs ", "Dr. ", "Smt. ", "Shri "]) + x if rnd.random() < .08 else x
def digits(k, hi=.15):
    t = "".join(rnd.choice("0123456789") for _ in range(k)); return "".join(chr(0x966 + int(c)) for c in t) if rnd.random() < hi else t
def num():
    r = rnd.random()
    return rnd.choice("6789") + digits(9, 0) if r < .35 else "folio " + digits(7) + "/" + digits(2) if r < .6 else "ABCPK" + digits(4) + "L" if r < .72 else "account no " + digits(12) if r < .86 else f"{rnd.choice(GM)}{digits(2, 0)}@{rnd.choice(['x.in', 'gmail.com'])}"
PLACES = "Palakkad Hubballi Howrah Rourkela Anna-Nagar Vizag Ooty Aizawl Imphal Guntur Jaipur Kochi Salem Thane Nadiad Mysuru Karur".replace("-", " ").split()
WORDS = ["called", "asked why the SIP failed", "and", "of", "from", "wants a refund", "wrote to", "Customer", "Nominee", "Investor", "Please check", "Branch", "Statement", "Transfer", "ka folio", "says", "with", "Request", "Mandate", "Redemption", "Kindly", "Urgent", "nominee form", "late again", "Distributor", "Broker", "son of", "w/o", "Hello"]
keys = list(DIRS)
for i in range(n):
    out, at, t = [], [], ""
    for j in range(rnd.randint(2, 6)):
        r = rnd.random(); who = r < .33
        p = person() if who else num() if r < .58 else rnd.choice(PLACES) if r < .66 else rnd.choice(CL + ["Groww", "Anand Rathi", "Lakshmi Vilas", "Kalyan Jewellers"]) if r < .74 else rnd.choice(list(STAFF)).title() if r < .78 else rnd.choice(WORDS)
        if t: t += rnd.choices([" ", ", ", " / ", "-", "  ", ". ", "\n", "_", ""], [58, 14, 6, 4, 4, 7, 3, 2, 2])[0]
        if who: at.append([len(t), len(t) + len(p)])
        t += p
    t += rnd.choice([".", "", " today.", ".pdf"])
    k = keys[i % 4]; d = DIRS[k]; m = L if t.endswith(".pdf") else H
    hid = sorted((f.start, f.end, f.kind) for f in m.find(None, t, gatekeeper=False, directory=d))
    tag = sorted((f.start, f.end, f.type) for f in D.detect(t, d, kfin_domains=[]))
    print(json.dumps([f"clients{k[0]} staff{k[1]}", t, hid, tag, at], ensure_ascii=False))
