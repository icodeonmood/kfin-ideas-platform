"""BLD-C279 part 2's price (lane E, 6 Dec: more than 1 s per save is to be told before it lands). At a save that replaces a text with a name hidden
in it, the old words are read once more as r8 read names: pii.detect.detect with more=False (hide/detect.py first_names, with the tables the
database gives, which are cached). Timed against the read of the new words that every save makes anyway, for messages of about 3,000 characters
with 30 customers, typed over. Made-up names from the tables and made-up numbers only. Usage: c279_cost.py <worker dir> <tables dir> <seed> <n>"""
import os, random, statistics, sys, time
root, tabs = sys.argv[1:3]; os.environ["APP_ENV"] = "test"; sys.path.insert(0, root); os.chdir(root)
from hide import detect as H
from pii import detect as D
assert hasattr(H, "first_names"), "not a BLD-C279 build"
rnd = random.Random(int(sys.argv[3])); n = int(sys.argv[4])
rd = lambda f: [w for w in open(f"{tabs}/{f}", encoding="utf-8").read().split("\n") if w and not w.startswith("#")]
G, S = rd("given.txt") + rd("given_more.txt"), rd("surnames.txt") + rd("surnames_more.txt")
P = D.Directory(employee_names={}, clients={}).compile()
FILL = ["called the branch twice about the SIP that failed", "asked why the redemption is late", "wants the nominee form again",
        "says the mandate bounced last month", "wrote to us about the statement", "could not log in to update the bank details"]
def message(k=30):
    parts = []
    for _ in range(k):
        name = f"{rnd.choice(G)} {rnd.choice(S)}".title() if rnd.random() < .7 else f"{rnd.choice(G)} {rnd.choice(G)} {rnd.choice(S)}".title()
        parts.append(f"{name} {rnd.randrange(6 * 10**9, 10**10)} {rnd.choice(FILL)}." if rnd.random() < .6 else f"{name} {rnd.choice(FILL)}.")
    t = " ".join(parts)
    while len(t) < 3000:
        t += " " + rnd.choice(FILL).capitalize() + "."
    return t
H.find(None, "Sunita Joshi 9876543210", gatekeeper=False, directory=P)
save, extra, chars, names = [], [], [], []
for _ in range(n):
    old, new = message(), message()
    a = time.process_time(); H.find(None, new, gatekeeper=False, directory=P); b = time.process_time()
    found = D.detect(old, P, kfin_domains=[], births=False, more=False); c = time.process_time()
    save.append(b - a); extra.append(c - b); chars.append(len(old)); names.append(sum(f.type == "PERSON" for f in found))
med = statistics.median
print(f"{n} messages typed over: {min(chars)} to {max(chars)} characters, 30 customers each ({med(names):.0f} names read in the old words, median)")
print(f"the read of the new words, every save: median {med(save):.3f} s, max {max(save):.3f} s")
print(f"part 2's read of the old words, added:  median {med(extra):.3f} s, max {max(extra):.3f} s")
print(f"added, as a share of the save's own read: median {med(e / s for e, s in zip(extra, save)):.0%}")
print("VERDICT:", "over 1 s per save, tell lane E" if max(extra) > 1 else "under 1 s per save at the slowest")
