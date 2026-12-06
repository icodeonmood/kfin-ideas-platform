"""BLD-C275: the same finds, only faster? more_mix.py's texts, short ones and sheets of hundreds of pieces, read with any mix of what the assistant quotes (quotes that run into each other), what is known, what is carried and
masks typed or stored in the text. Prints EVERY find as it comes out: [text number, hash of the text, reading, finds]. Two versions must give the same file (cmp).
Usage: same_finds.py <worker dir> <tables dir> <seed> <n>"""
import hashlib, json, os, random, re, sys
here = os.path.dirname(os.path.abspath(__file__)); src = open(f"{here}/more_mix.py", encoding="utf-8").read()
exec(compile(src[:src.index("keys = list(DIRS)")], "more_mix", "exec"))  # my own file beside this one: its words, names and numbers
keys = list(DIRS); full = lambda fs: [[f.start, f.end, f.kind, f.value, f.found_by, f.carried] for f in fs]
def text():
    r = rnd.random(); k = rnd.randint(1, 7) if r < .7 else rnd.randint(20, 60) if r < .95 else rnd.randint(200, 500); sheet = rnd.random() < .5; t = ""
    for j in range(k):
        r = rnd.random(); p = person() if r < .45 else num() if r < .7 else rnd.choice(PLACES) if r < .75 else rnd.choice(CL + ["Groww", "Anand Rathi"]) if r < .8 else rnd.choice(list(STAFF)).title() if r < .84 else "Name ••••ka" if r < .87 else "Phone ••••10" if r < .89 else rnd.choice(WORDS)
        if t: t += rnd.choice(["\t", "\n", " "]) if sheet else rnd.choices([" ", ", ", " / ", "-", "  ", ". ", "\n", "_", ""], [58, 14, 6, 4, 4, 7, 3, 2, 2])[0]
        t += p
    return t + rnd.choice([".", "", " today.", ".pdf"])
def piece(t):
    w = [m.span() for m in re.finditer(r"\S+", t)]; i = rnd.randrange(len(w)); a, b = w[i][0], w[min(i + rnd.randrange(4), len(w) - 1)][1]
    if rnd.random() < .2 and b - a > 3: a += 1
    return t[a:b].strip(" .,/-_\n\t")
for i in range(n):
    t = text(); d = DIRS[keys[rnd.randrange(4)]]; by = lambda: rnd.choice(["reviewer", "patterns", "gatekeeper"]); kind = lambda q: "phone" if sum(c.isdigit() for c in q) > 4 else "name"
    some = lambda most: {q: (kind(q), by()) for q in ([piece(t) for _ in range(rnd.randint(0, most))] + [person() for _ in range(rnd.randint(0, most))]) if any(c.isalnum() for c in q)}
    r = rnd.random(); gate = [H.Found(s, e, kind(q), t[s:e], "gatekeeper") for q in some(6) for s, e in H.occurrences(t, q)] if r < .5 else []
    known = some(8) if rnd.random() < .5 else {}; carried = some(25) if rnd.random() < .6 else {}; masked = rnd.random() < .3; m = L if t.endswith(".pdf") and rnd.random() < .5 else H
    kw = {"gate": gate, "known": known} if m is L else {"gate": gate, "known": known, "carried": carried, "masked": masked}
    try: out = full(m.find(None, t, gatekeeper=False, directory=d, **kw))
    except Exception as e: out = [type(e).__name__, str(e)[:80]]
    tag = [[f.start, f.end, f.type, f.value] for f in D.detect(t, d, kfin_domains=[])]
    print(json.dumps([i, hashlib.sha256(t.encode()).hexdigest()[:10], len(t), [len(gate), len(known), len(carried), masked, m is L], out, tag], ensure_ascii=False), flush=True)
