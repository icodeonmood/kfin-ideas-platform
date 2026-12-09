"""BLD-C269 part 1's counts (lane A, W-710): a name the rules hide beside a detail is now hidden where the same text says it
again (`hide.detect._said_again`). One made-up corpus, each text read four ways by one build, lane C's c/same-text-1:
  m1  main's first save: `find` with `_said_again` switched off (the branch only adds it, so this is main's path);
  n1  the first save now;
  m2  main's next save of the same words: `known` = what m1 hid, with the full names inside a name the rules found, as
      `core.known_values` reads them back (lane C's `_next_save` helper);
  n2  the next save now, from what n1 hid (it should change nothing).
Mode "texts": one JSON line per text, [id, group, class, text, labels [[label, start, end]...], m1, n1, m2, n2].
Mode "fix": main saved again and again until nothing changes, as m*.
Mode "blob": main's own hide/detect.py has been copied over; m1 and m2 only, to check the switch-off against main itself.
Mode "sheets": made-up long sheets, the name model stood in by the generator's own spans, as lane C's test does; the time of
main's reading of the names and of `_said_again` after it.
Made-up names and words only; no held names. args: worker dir, seed, mode"""
import json, os, random, sys, time

root, seed, mode = os.path.abspath(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
os.environ["APP_ENV"] = "test"; sys.path.insert(0, root); os.chdir(root)
from pathlib import Path  # noqa: E402

from hide import detect as H  # noqa: E402
from pii import detect as D  # noqa: E402

NOW = getattr(H, "_said_again", None)
assert mode == "dry" or (NOW is None) == (mode == "blob"), "blob mode needs main's detect.py, the others lane C's"


def off(text, chosen, *a, **k):  # noqa: ANN001, ANN002, ANN003, ANN201
    return chosen


def read(x, d, known=None, now=True):  # noqa: ANN001, ANN201
    if NOW is not None:
        H._said_again = NOW if now else off
    return H.find(None, x, gatekeeper=False, directory=d, known=known or None)


def next_known(found):  # noqa: ANN001, ANN201
    known = {f.value: (f.kind, f.found_by) for f in found}
    for value, hidden in list(known.items()):
        for name in H.names_in(value) if hidden == ("name", "patterns") else ():
            known.setdefault(name, hidden)
    return known


sp = lambda fs: sorted([f.start, f.end] for f in fs)  # noqa: E731
given, surnames = D._lexicon()
ok = lambda w: w.isalpha() and w.isascii() and len(w) > 2  # noqa: E731
BOTH = sorted(w for w in given & surnames if ok(w)); G1 = sorted(w for w in given - surnames if ok(w)); S1 = sorted(w for w in surnames - given if ok(w))
rnd = random.Random(seed); cap = str.title
print(json.dumps(["tables", len(BOTH), len(G1), len(S1)]), flush=True)

if mode == "sheets":
    def sheet(rows_names, with_detail):  # rows: (name, has a phone)
        rows, spans, at = [], [], 0
        for i, (name, ph) in enumerate(zip(rows_names, with_detail, strict=True)):
            row = f"{name}\t{9876500000 + i}\n" if ph else f"{name}\tpaid\n"
            rows.append(row); spans.append((at, at + len(name))); at += len(row)
        return "".join(rows), spans

    def chain(n):  # row 0 has a phone; row i says name i-1 and name i, no number: each name hidden only through the one before
        ns = [f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}" for _ in range(n)]
        rows, spans, at = [], [], 0
        for i, name in enumerate(ns):
            row = f"{name}\t{9876500000}\n" if i == 0 else f"{ns[i - 1]} and {name} paid\n"
            if i:
                spans.append((at, at + len(ns[i - 1]))); spans.append((at + len(ns[i - 1]) + 5, at + len(ns[i - 1]) + 5 + len(name)))
            else:
                spans.append((at, at + len(name)))
            rows.append(row); at += len(row)
        return "".join(rows), spans

    R = 20_000
    made = lambda: f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}"  # noqa: E731
    pool_g, pool_s = rnd.sample(G1, 50), rnd.sample(S1, 50)
    small = lambda: f"{cap(rnd.choice(pool_g))} {cap(rnd.choice(pool_s))}"  # noqa: E731
    one = made(); diff = [made() for _ in range(R)]; twice = [made() for _ in range(R)]; pool = [small() for _ in range(R)]
    SHEETS = [
        ("20,000 rows, one name, each with a phone", lambda: sheet([one] * R, [True] * R)),
        ("20,000 different names, each with a phone", lambda: sheet(diff, [True] * R)),
        ("20,000 customers with a phone, then each said again with none", lambda: sheet(twice + twice, [True] * R + [False] * R)),
        ("20,000 rows from 50 x 50 names (2,500), every other row with a phone", lambda: sheet(pool, [i % 2 == 0 for i in range(R)])),
        ("20,000 rows from 50 x 50 names, one row in 100 with a phone", lambda: sheet(pool, [i % 100 == 0 for i in range(R)])),
        ("a chain of 200 rows: each row names the one before", lambda: chain(200)),
        ("a chain of 1,000 rows", lambda: chain(1000)),
        ("a chain of 3,000 rows", lambda: chain(3000)),
        ("a chain of 20,000 rows", lambda: chain(20000)),
    ]
    for label, make in SHEETS:
        text, spans = make()
        t0 = time.perf_counter()
        phones = H.pattern_finds(text)
        near = H._outside(text, H.names_near(text, spans, phones), phones)
        chosen = H.non_overlapping([*phones, *near])
        t1 = time.perf_counter()
        out = NOW(text, chosen, lambda: spans)
        t2 = time.perf_counter()
        names_main = sum(f.kind == "name" for f in chosen); names_now = sum(f.kind == "name" for f in out)
        print(json.dumps(["sheet", label, len(text), round(t1 - t0, 2), round(t2 - t1, 2), names_main, names_now]), flush=True)
    sys.exit(0)

# ---- the directory: colleagues, a made-up staff list, made-up clients that hold a person's name, the seed repo's terms ----
COLLEAGUES = ["Meera Joshi", "Arjun Nair", "Kavitha Rao", "Sanjay Menon"]
STAFF = list(COLLEAGUES)
while len(STAFF) < 300:
    s_ = f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}"
    if s_ not in STAFF:
        STAFF.append(s_)
CLIENT_PERSON = ["Harish Mehta", "Pranav Shah", "Devika Rao", "Lakshmi Narayan", "Mohan Lal", "Rekha Iyer", "Suresh Kumar", "Gopal Krishna"]
CLIENT_TAIL = ["Securities", "Wealth", "Capital", "Finance", "Investments", "Asset Management", "Broking", "Finserv"]
CLIENTS = {f"{p} {t}": "CLIENT_AMC" for p, t in zip(CLIENT_PERSON, CLIENT_TAIL, strict=True)}
_, terms = D._repo_clients_and_terms(Path(root).parents[1] / "seed" / "company-repo")
DIR = D.Directory(employee_names={D.normalise_name(c): f"u-synthetic-{i}" for i, c in enumerate(STAFF)}, clients=CLIENTS,
                  never_person=set(terms) | {c.casefold() for c in CLIENTS}).compile()
print(json.dumps(["directory", len(STAFF), len(CLIENTS), len(terms)]), flush=True)
staffset = {s.casefold() for s in STAFF} | {c.casefold() for c in CLIENT_PERSON}
not_staff = lambda n: n.casefold() not in staffset  # noqa: E731

REGIONS = ["Thangaraj Muthusamy", "Anbuselvan Ponnusamy", "Kalaiselvi Murugesan", "Vaidehi Ramaswamy", "Sirisha Gollapudi",
           "Satyanarayana Boppana", "Koteswara Rao Vemula", "Padmavathi Dasari", "Unnikrishnan Nambiar", "Biju Kuriakose",
           "Lissy Varghese", "Sasidharan Pillai", "Basavaraj Hiremath", "Manjunath Gowda", "Savithri Bhat", "Nagaratna Hegde",
           "Debjani Chattopadhyay", "Sudeshna Ganguly", "Tapan Kumar Saha", "Ishani Sengupta", "Sunita Joshi", "Deepak Wadhwani",
           "Farhan Qureshi", "Rajesh Agarwal", "Priyanka Chauhan", "Mahesh Patel", "Snehal Deshmukh", "Harpreet Singh",
           "Temjen Longkumer", "Rinchen Dorjee", "Mridul Hazarika", "Zothanpuii Sailo", "Dipankar Boro"]
CUST = [("region", lambda i: REGIONS[i % len(REGIONS)]),
        ("given + both", lambda i: f"{cap(rnd.choice(G1))} {cap(rnd.choice(BOTH))}"),
        ("both + surname", lambda i: f"{cap(rnd.choice(BOTH))} {cap(rnd.choice(S1))}"),
        ("given + surname", lambda i: f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}"),
        ("three words", lambda i: f"{cap(rnd.choice(G1))} {cap(rnd.choice(BOTH))} {cap(rnd.choice(S1))}")]
DEVA = ["सुनीता जोशी", "राजेश अग्रवाल", "प्रियंका चौहान", "महेश पटेल", "दीपक वाधवानी", "कविता शर्मा", "रमेश वर्मा", "अंजलि मिश्रा"]
DETAIL = ["{c} called from 9876543210.", "Folio 1234567/89 belongs to {c}.", "Customer {c} folio 1234567/89 is late.",
          "Nominee {c} PAN ABCPK1234L.", "Ms {c}, asha40@gmail.com, came today.", "Jaipur {c} 9876543210 called."]
texts = []


def add(grp, cls, parts):  # parts: strings and (label, string) pairs, joined in order
    x, labels = "", []
    for p in parts:
        if isinstance(p, tuple):
            labels.append([p[0], len(x), len(x) + len(p[1])]); x += p[1]
        else:
            x += p
    texts.append((grp, cls, x, labels))


def detail(c, k=None):  # a detail sentence with the customer's name labelled "first"
    t = DETAIL[rnd.randrange(len(DETAIL))] if k is None else DETAIL[k]
    a, b = t.split("{c}")
    return [a, ("first", c), b]


# (1) the gain: a customer's name beside a detail, said again in the rest of the text with no detail beside it.
AGAIN = [
    ("plain", lambda c, d: [" ", ("again", c), " wants a refund."]),
    ("mid-sentence", lambda c, d: [" Please call ", ("again", c), " back tomorrow."]),
    ("in capitals", lambda c, d: [" ", ("again", c.upper()), " wants a refund."]),
    ("in small letters", lambda c, d: [" we spoke to ", ("again", c.lower()), " again."]),
    ("possessive", lambda c, d: [" ", ("again", c), "'s request is pending."]),
    ("twice more", lambda c, d: [" Then ", ("again", c), " wrote. Later ", ("again", c), " called."]),
    ("on a new line", lambda c, d: ["\n", ("again", c), " - no reply yet"]),
    ("beside another customer, who is said again", lambda c, d: [" ", ("again", c), " came with ", ("other customer", d), ". ", ("other customer", d), " will call."]),
    ("first name alone", lambda c, d: [" ", ("first name alone", c.split()[0]), " wants a refund."]),
]
for label, make in CUST:
    for i in range(70):
        c = make(i)
        for shape, rest in AGAIN:
            d = f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}"
            for _ in range(2):
                add("again", f"{label}|{shape}", [*detail(c), *rest(c, d)])
for c in DEVA:
    for _ in range(3):
        add("again", "devanagari|plain", [("first", c), " ने 9876543210 से फोन किया। ", ("again", c), " को रिफंड चाहिए।"])
        add("again", "devanagari|mid-sentence", ["Folio 1234567/89 ", ("first", c), " का है। कल ", ("again", c), " ने फिर पूछा।"])

# (2a) a one-word name hidden with a capital, then the same word as an ordinary word in the same text.
ONE_HI = ("Asha Kiran Pooja Deepak Prem Anand Shanti Vijay Sagar Suraj Roshni Kamal Raja Rani Jyoti Neel Sona Moti Heera Chanda "
          "Barkha Basant Sundar Gyan Shakti Mukti Seema Daya Karuna Mamta Nirmal Sukh Lakshmi Ganga Dharam Karam Bahar Chaman "
          "Gulab Hira Sitara Tara Chandni Kusum Pushpa Kanchan Amrit Param Raj").split()
ONE_EN = "Will Mark Hope Grace Joy Rose Faith Bill Sunny Rich Dawn May June April Summer Ruby Pearl Lily Amber Crystal Victor Prince Baby Honey Lucky Happy Rocky Dolly".split()
ORD = [("small letters", lambda w: [" mujhe ", ("ordinary word", w.lower()), " hai ki paisa aayega."]),
       ("small letters", lambda w: [" The word ", ("ordinary word", w.lower()), " is on the form."]),
       ("small letters", lambda w: [" koi ", ("ordinary word", w.lower()), " nahi hai."]),
       ("capital, starts a sentence", lambda w: [" ", ("ordinary word", w), " is what the form says."])]
for src, words in (("Hindi word", ONE_HI), ("English word", ONE_EN)):
    for w in words:
        for k in range(3):
            for kind, rest in ORD:
                add("ordinary", f"{src}|{kind}", [*detail(w, k), *rest(w)])

# (2b) colleagues: in the sentence that says the customer again; a one-word customer who is a colleague's first name; a
# customer who shares a colleague's first name.
KSH = [("after", lambda c, k: [" ", ("again", c), " spoke to ", ("colleague", k), " again."]),
       ("before", lambda c, k: [" ", ("colleague", k), " met ", ("again", c), " today."]),
       ("in a list", lambda c, k: [" ", ("again", c), ", ", ("colleague", k), " and the desk met."]),
       ("run together", lambda c, k: ["\n", ("again", c), " ", ("colleague", k), " desk 2"])]
for label, make in CUST[1:]:
    for i in range(40):
        c = make(i)
        for shape, rest in KSH:
            add("colleague", f"{label}|{shape}", [*detail(c), *rest(c, rnd.choice(STAFF))])
for k in COLLEAGUES:
    kf, kl = k.split()
    for j in range(3):
        add("colleague", "one-word customer, a colleague's first name|then the colleague", [*detail(kf, j), " ", ("colleague", k), " will call back."])
        c = f"{kf} {cap(rnd.choice(S1))}"
        add("colleague", "customer with a colleague's first name|both", [*detail(c, j), " ", ("again", c), " and ", ("colleague", k), " met."])
        c = f"{cap(rnd.choice(G1))} {kl}"
        add("colleague", "customer with a colleague's surname|both", [*detail(c, j), " ", ("again", c), " and ", ("colleague", k), " met."])

# (2c) clients whose name holds a person's: the customer is that person, or another one beside the client.
for p, (client, _) in zip(CLIENT_PERSON, CLIENTS.items(), strict=True):
    for j in range(len(DETAIL)):
        add("client", "the customer's name inside the client's|client said after", [*detail(p, j), " ", ("client", client), " sent the statement."])
        add("client", "the customer's name inside the client's|both after", [*detail(p, j), " ", ("again", p), " asked ", ("client", client), " for it."])
        add("client", "the customer's name inside the client's|client first", [("client", client), " folio 1234567/89 for ", ("first", p), ". ", ("again", p), " called again."])
        c = f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}"
        add("client", "another customer|client beside the name said again", [*detail(c, j), " ", ("again", c), " invests with ", ("client", client), "."])

# (2d) names and words beside the name said again that are not a customer's: a person not in the directory (an RM, a
# distributor), the seed repo's glossary terms, and BLD-C281's classes of ordinary capitalised words.
W = {
    "role and cue words": "Customer Investor Client Nominee Distributor Agent Manager Officer Executive Sir Madam Team Desk Support Caller Holder Applicant Guardian Please Kindly Dear Regards".split(),
    "places": "Chennai Madurai Salem Erode Kochi Thrissur Kottayam Mysuru Hubballi Udupi Guntur Nellore Warangal Siliguri Howrah Shillong Aizawl Jorhat Cuttack Puri Anna~Nagar Gandhi~Nagar Salt~Lake".split(),
    "branches": "T~Nagar~Branch Anna~Nagar~Branch Salt~Lake~Branch MG~Road~Branch Koramangala~Branch Andheri~West~Branch Banjara~Hills~Branch Mylapore~Branch Head~Office Zonal~Office".split(),
    "fund houses": "Sundaram~Mutual~Fund Nippon~India Kotak~Mahindra Mirae~Asset Canara~Robeco Franklin~Templeton Motilal~Oswal Mahindra~Manulife Baroda~BNP~Paribas Shriram Bajaj~Finserv".split(),
    "products": "SIP ELSS Flexi~Cap Liquid~Fund Gilt~Fund Index~Fund Balanced~Advantage Bluechip Growth~Plan Direct~Plan IDCW NFO CAS KYC NAV Mandate NACH".split(),
    "everyday words, capital": "Rose Grace Joy Mercy Sunny Prince Baby Raja Rani Maya Bala Mala Lal Ram Dev Jaya Mani Amma Anna Akka Statement Transfer Monday March April".split(),
}
TERMS = sorted(t for t in terms if t.replace(" ", "").isalpha() and 2 < len(t) < 30)
BESIDE = [("after", lambda c, w, lab: [" ", ("again", c), " visited ", (lab, w), " today."]),
          ("before", lambda c, w, lab: [" ", (lab, w), " sent ", ("again", c), " a letter."]),
          ("run together", lambda c, w, lab: [" ", ("again", c), " ", (lab, w), " desk 2."])]
for cls, words in [*W.items(), ("glossary terms", [cap(t).replace(" ", "~") for t in TERMS])]:
    for w in (w.replace("~", " ") for w in words):
        for shape, rest in BESIDE:
            c = CUST[1 + rnd.randrange(4)][1](0)
            add("beside", f"{cls}|{shape}", [*detail(c), *rest(c, w, "word: " + cls)])
for i in range(150):
    p = f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}"
    if not not_staff(p):
        continue
    c = CUST[1 + rnd.randrange(4)][1](0)
    for shape, rest in [("RM after", lambda c, p: [" ", ("again", c), " was referred by distributor ", ("person, not a customer", p), "."]),
                        ("RM before", lambda c, p: [" RM ", ("person, not a customer", p), " met ", ("again", c), " today."]),
                        ("of the AMC", lambda c, p: [" ", ("again", c), " spoke to ", ("person, not a customer", p), " of the AMC."])]:
        add("beside", f"person not in the directory|{shape}", [*detail(c), *rest(c, p)])

print(json.dumps(["texts", len(texts)]), flush=True)
if mode == "dry":
    print(json.dumps(["by group", dict(__import__("collections").Counter(t[0] for t in texts))]))
    for t in texts[:: max(1, len(texts) // 12)]:
        print(json.dumps([t[0], t[1], t[2], [(lab, t[2][a:b]) for lab, a, b in t[3]]], ensure_ascii=False))
    sys.exit(0)
for i, (grp, cls, x, labels) in enumerate(texts):
    m1 = read(x, DIR, now=False); m2 = read(x, DIR, next_known(m1), now=False)
    if mode == "blob":
        print(json.dumps([i, grp, cls, x, labels, sp(m1), None, sp(m2), None], ensure_ascii=False), flush=True)
        continue
    if mode == "fix":  # main saved again and again until nothing changes (at most 10 saves)
        prev, k = m2, 2
        while k < 10:
            nxt = read(x, DIR, next_known(prev), now=False); k += 1
            if sp(nxt) == sp(prev):
                break
            prev = nxt
        print(json.dumps([i, grp, cls, x, labels, None, None, sp(prev), k], ensure_ascii=False), flush=True)
        continue
    n1 = read(x, DIR); n2 = read(x, DIR, next_known(n1))
    print(json.dumps([i, grp, cls, x, labels, sp(m1), sp(n1), sp(m2), sp(n2)], ensure_ascii=False), flush=True)
