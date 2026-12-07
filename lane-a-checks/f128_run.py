"""BLD-F128's counts (lane A, W-682): a person's name that runs into a colleague's is cut at the colleague (lane F) where
main dropped it whole. One made-up corpus, read by one build (main, cut or narrow, chosen by the caller's copy of
pii/detect.py), one JSON line per text: [id, group, class, text, (start, end) of the value looked at, hide.detect.find spans,
pii.detect.detect spans, and for the over-hiding groups (start, end) of the colleague's name]. The corpus is BLD-C281's
(same seed, same generation, so its 1,500 colleague texts are the ones of run 47783920164) plus three groups read with a
made-up staff list of 300 and the seed repo's clients and glossary terms, as the directory has them in production. Only the
colleague groups are read. Made-up words and names only. args: worker dir, seed"""
import base64, json, os, random, sys

root, seed = os.path.abspath(sys.argv[1]), int(sys.argv[2]); here = os.path.dirname(os.path.abspath(__file__))
os.environ["APP_ENV"] = "test"; sys.path.insert(0, root); os.chdir(root)
from hide import detect as H
from pii import detect as D

P = D.Directory(employee_names={}, clients={}).compile()
given, surnames = D._lexicon(); core_given, core_surnames = D._first_lexicon()
ok = lambda w: w.isalpha() and w.isascii() and len(w) > 2  # noqa: E731
BOTH = sorted(w for w in given & surnames if ok(w)); G1 = sorted(w for w in given - surnames if ok(w)); S1 = sorted(w for w in surnames - given if ok(w))
CORE_BOTH = {w for w in core_given & core_surnames if ok(w)}
rnd = random.Random(seed); cap = str.title
print(json.dumps(["tables", len(BOTH), len(CORE_BOTH), len(G1), len(S1)]), flush=True)

CUES = ["Customer {}", "Investor {} called twice.", "Mr {} 9876543210 asked why the SIP failed.", "Smt {} folio 1234567/89", "Dr {} wrote again.",
        "Ms {}, asha40@gmail.com, came today.", "Sir, {} folio 1234567/89 is late.", "Folio 1234567/89 belongs to {}.", "Nominee {} PAN ABCPK1234L",
        "We told {} to wait a week. Phone 9876543210."]
REGIONS = {"Tamil": ["Thangaraj Muthusamy", "Anbuselvan Ponnusamy", "Senthilkumar Palanisamy", "Kalaiselvi Murugesan", "Elangovan Chinnasamy", "Tamilarasi Veerappan", "Muthulakshmi Arumugam", "Vaidehi Ramaswamy"],
           "Telugu": ["Venkata Narasimha Reddy", "Sirisha Gollapudi", "Nagarjuna Chintalapati", "Satyanarayana Boppana", "Koteswara Rao Vemula", "Padmavathi Dasari", "Ramakrishna Tadepalli"],
           "Malayalam": ["Unnikrishnan Nambiar", "Biju Kuriakose", "Sreelekha Variyar", "Anoop Chandrasekharan", "Lissy Varghese", "Sasidharan Pillai", "Rejitha Kurup"],
           "Kannada": ["Basavaraj Hiremath", "Shivalingappa Patil", "Manjunath Gowda", "Savithri Bhat", "Nagaratna Hegde", "Puttaswamy Gowda", "Chandrakala Shetty"],
           "Bengali": ["Subhashish Mukhopadhyay", "Debjani Chattopadhyay", "Anirban Bhattacharjee", "Sudeshna Ganguly", "Moushumi Biswas", "Tapan Kumar Saha", "Ishani Sengupta"],
           "North and West": ["Sunita Joshi", "Deepak Wadhwani", "Farhan Qureshi", "Rajesh Agarwal", "Priyanka Chauhan", "Mahesh Patel", "Snehal Deshmukh", "Harpreet Singh"],
           "North-east": ["Lalthanmawia Ralte", "Temjen Longkumer", "Rinchen Dorjee", "Mridul Hazarika", "Banrilang Kharkongor", "Zothanpuii Sailo", "Dipankar Boro"]}
held_file = f"{here}/regions_held.b64"  # mine alone: never on a branch, so a run on CI has none
held = json.loads(base64.b64decode(open(held_file, "rb").read().strip())) if os.path.exists(held_file) else {}
names = [("region", r, n) for r, ns in REGIONS.items() for n in ns] + [("held", r, n) for r, ns in held.items() for n in ns]
pick = lambda xs, k: [xs[i] for i in sorted(rnd.sample(range(len(xs)), min(k, len(xs))))]  # noqa: E731
for g, b in zip(pick(G1, 300), pick(BOTH, 300), strict=True):
    names.append(("made", "given + both", f"{cap(g)} {cap(b)}"))
for b, s in zip(pick(BOTH, 200), pick(S1, 200), strict=True):
    names.append(("made", "both + surname", f"{cap(b)} {cap(s)}"))
for a, b in zip(pick(BOTH, 200), pick(BOTH, 200), strict=True):
    names.append(("made", "both + both", f"{cap(a)} {cap(b)}"))
for g, b, s in zip(pick(G1, 150), pick(BOTH, 150), pick(S1, 150), strict=True):
    names.append(("made", "given + both + surname", f"{cap(g)} {cap(b)} {cap(s)}"))
CB = sorted(CORE_BOTH)  # the core tables' both-table words: the only ones `known` (core=True) can change
# Made-up first names that are in neither table (the demo's gap: "Vaidehi" unknown, "Ramaswamy" in both): only those not found are kept.
ODD = [w for w in "Vaidehi Zorawar Ilakkiya Thenmozhi Yazhini Inbaraj Mahizh Nivedha Pavithran Agilan Nilavan Ezhil Iniyan Kuzhali Mugilan Tamizh Vennila Aadhira Charvi Dakshayani Eshwari Gargi Hamsa Ishwarya Keerthana Madhumitha Oviya Pranitha Rasika Tharani Ujwala Yamuna Zenobia Bhuvanesh Chirag Devansh Eklavya Falgun Girish Hridaan Ivaan Jivitesh Kushagra Lakshit Mayank Nakul Ojas Parth Rudransh Shaurya Tanmay Utkarsh Vihaan Yuvraj Zayan Aarohi Bhavna Chhavi Drishti Ekta Gauri Himani Ira Jhanvi Kavya Lipika Mahika Navya Ojasvi Prisha Riya Saanvi Tvisha Urvi Vanya Yashvi Zara".split() if w.lower() not in given and w.lower() not in surnames]
print(json.dumps(["odd first names", len(ODD)]), flush=True)
for o, b in zip([ODD[i % len(ODD)] for i in range(300)], pick(BOTH, 300), strict=True):
    names.append(("made", "unknown + both", f"{o} {cap(b)}"))
for b, o in zip(pick(BOTH, 200), [ODD[(i * 7) % len(ODD)] for i in range(200)], strict=True):
    names.append(("made", "both + unknown", f"{cap(b)} {o}"))
for o in [ODD[(i * 3) % len(ODD)] for i in range(100)]:
    names.append(("made", "unknown + core both", f"{o} {cap(rnd.choice(CB))}"))
for g in pick(G1, 100):
    names.append(("made", "given + core both", f"{cap(g)} {cap(rnd.choice(CB))}"))
for s in pick(S1, 100):
    names.append(("made", "core both + surname", f"{cap(rnd.choice(CB))} {cap(s)}"))

W = {
    "role and cue words": "Customer Investor Client Nominee Distributor Agent Manager Officer Executive Mr Mrs Ms Smt Shri Dr Sir Madam Sister Brother Uncle Aunty Ji Saab Team Desk Support Caller Holder Applicant Guardian Minor Joint Please Kindly Dear Regards".split(),
    "places": "Chennai Madurai Salem Erode Palani Karur Vellore Thanjavur Kochi Thrissur Kottayam Kollam Palakkad Mysuru Hubballi Belagavi Udupi Guntur Nellore Kurnool Warangal Siliguri Howrah Durgapur Shillong Aizawl Imphal Kohima Jorhat Cuttack Puri Rourkela Anna~Nagar Gandhi~Nagar Salt~Lake Krishna~Nagar".split(),
    "branches": "T~Nagar~Branch Anna~Nagar~Branch Salt~Lake~Branch MG~Road~Branch Koramangala~Branch Andheri~West~Branch Connaught~Place~Branch Banjara~Hills~Branch Park~Street~Branch Mylapore~Branch Adyar~Branch Jayanagar~Branch Kakkanad~Branch Hitech~City~Branch Ballygunge~Branch Branch Office Zonal~Office Head~Office".split(),
    "fund houses": "Sundaram~Mutual~Fund HDFC~Mutual~Fund SBI~Mutual~Fund Nippon~India Aditya~Birla~Sun~Life Kotak~Mahindra Axis~Mutual~Fund Mirae~Asset Canara~Robeco Franklin~Templeton DSP Quant Motilal~Oswal PPFAS UTI ICICI~Prudential Bandhan Edelweiss Invesco Mahindra~Manulife Baroda~BNP~Paribas Union~Mutual~Fund LIC~Mutual~Fund Navi WhiteOak Samco Helios Old~Bridge Shriram Bajaj~Finserv Trust~Mutual~Fund ITI JM~Financial".split(),
    "products": "SIP STP SWP ELSS Flexi~Cap Large~Cap Mid~Cap Small~Cap Liquid~Fund Overnight~Fund Gilt~Fund Index~Fund Arbitrage~Fund Balanced~Advantage Hybrid~Fund Contra Focused~Fund Value~Fund Dividend~Yield Nifty Sensex Bluechip Growth~Plan Direct~Plan Regular~Plan IDCW NFO CAS KYC NAV Folio Mandate NACH FATCA Redemption Switch".split(),
    "companies": "Sundaram Shriram Muthoot Manappuram Karur~Vysya Lakshmi~Vilas Godrej Birla Tata~Digital Kalyan~Jewellers Joyalukkas Ramco Murugappa Chola Ujjivan Suryoday Equitas Groww Zerodha Kuvera Paytm Anand~Rathi Geojit".split(),
    "everyday words, capital": "Rose Grace Joy Mercy Sunny Prince Baby Shine Dash Deep Day Pal Bala Mala Kala Maya Raja Rani Panda Rout Nag Kar Bose Lal Man Ram Dev Jaya Mani Selvi Amma Anna Akka Statement Nominee Transfer Monday March April May June".split(),
    "everyday words, lower case": "rose grace joy mercy sunny prince baby shine dash deep day pal bala mala kala maya raja rani panda rout nag kar bose lal man ram dev jaya mani amma anna akka dada didi babu naam kaam ghar din raat".split(),
}
T = ["{} folio 1234567/89 is late.", "{} branch 9876543210 called.", "Please check {} for folio 1234567/89.", "Customer says {} 9876543210 twice.", "9876543210 {} wait.", "{} again, 9876543210."]
texts = []
for grp, cls, n in names:
    for t in CUES:
        x = t.format(n); texts.append(("name", f"{grp}|{cls}", x, x.index(n), len(n)))
for cls, words in W.items():
    for w in (w.replace("~", " ") for w in words):
        for t in T:
            for b, kind in ((rnd.choice(BOTH), "all tables"), (rnd.choice(CB), "core tables")):
                b = cap(b)
                for shape in ("{w} {b}", "{b} {w}", "{w} {g} {b}", "{b} {s} {w}"):
                    v = shape.format(w=w, b=b, g=cap(rnd.choice(G1)), s=cap(rnd.choice(S1)))
                    x = t.format(v); at = x.index(v) + v.index(w); texts.append(("word", f"{cls}|{shape}|{kind}", x, at, len(w)))
# Lane C's ask (14:2x): a customer's name in the same capitalised run as a colleague's, before or after it, or across a new line.
# Made-up colleagues in their own Directory; the value looked at is the customer's name. Counted on main too: a gap before C281.
COLLEAGUES = ["Meera Joshi", "Arjun Nair", "Kavitha Rao", "Sanjay Menon"]
P2 = D.Directory(employee_names={D.normalise_name(c): f"u-synthetic-{i}" for i, c in enumerate(COLLEAGUES)}, clients={}).compile()
CUST = [("unknown + both", lambda: f"{rnd.choice(ODD)} {cap(rnd.choice(BOTH))}"), ("both alone", lambda: cap(rnd.choice(BOTH))),
        ("given + both", lambda: f"{cap(rnd.choice(G1))} {cap(rnd.choice(BOTH))}"), ("both + surname", lambda: f"{cap(rnd.choice(BOTH))} {cap(rnd.choice(S1))}"),
        ("unknown + core both", lambda: f"{rnd.choice(ODD)} {cap(rnd.choice(CB))}")]
SHAPES = ["Customer {c} {k} folio 1234567/89 is late.", "{k} {c} 9876543210 called.", "Customer {c}\n{k} folio 1234567/89 is late.",
          "{k}\n{c} 9876543210 called.", "Please ask {k} about {c}, folio 1234567/89."]
for label, make in CUST:
    for si, shape in enumerate(SHAPES):
        for _ in range(60):
            c, k = make(), rnd.choice(COLLEAGUES); x = shape.format(c=c, k=k); at = len(shape.split("{c}")[0].format(k=k))
            assert x[at : at + len(c)] == c
            texts.append(("colleague", f"{label}|shape {si + 1}: {shape.replace(chr(10), ' / ')}", x, at, len(c)))
# ---- BLD-F128 (W-682). A made-up staff list of 300 (a given-only and a surname-only word of our tables) and lane F's
# "Anita Desai"; clients and glossary terms from the seed company repo, as `build_directory` loads them.
from pathlib import Path  # noqa: E402

clients, terms = D._repo_clients_and_terms(Path(root).parents[1] / "seed" / "company-repo")
STAFF = ["Anita Desai"]
while len(STAFF) < 300:
    s_ = f"{cap(rnd.choice(G1))} {cap(rnd.choice(S1))}"
    if s_ not in STAFF:
        STAFF.append(s_)
P3 = D.Directory(employee_names={D.normalise_name(c): f"u-synthetic-s{i}" for i, c in enumerate(STAFF)}, clients=clients,
                 never_person=set(terms)).compile()
print(json.dumps(["directory", len(STAFF), len(clients), len(terms)]), flush=True)

def staff() -> str:
    return rnd.choice(STAFF)

# (1) The gap again, with the larger staff list and the repo's terms: the customer kinds and shapes of the colleague group.
for label, make in CUST:
    for si, shape in enumerate(SHAPES):
        for _ in range(30):
            c, k = make(), staff(); x = shape.format(c=c, k=k); at = len(shape.split("{c}")[0].format(k=k))
            assert x[at : at + len(c)] == c
            texts.append(("gap3", f"{label}|shape {si + 1}: {shape.replace(chr(10), ' / ')}", x, at, len(c)))
# (2) A colleague's own longer name, the staff list holding two of its words ("Anita Desai Kulkarni"). The value looked at
# is the extra word; the colleague's two words are the 6th field. A detail in the sentence (find hides a name only then),
# and one shape with none (the tagger's copy).
EXTRA = [("surname-only word after", lambda k: (k, cap(rnd.choice(S1)), "after")),
         ("both-table word after", lambda k: (k, cap(rnd.choice(BOTH)), "after")),
         ("given-only word after", lambda k: (k, cap(rnd.choice(G1)), "after")),
         ("given-only word before", lambda k: (k, cap(rnd.choice(G1)), "before")),
         ("initial before", lambda k: (k, rnd.choice("RSKMVPA") + ".", "before"))]
LSHAPES = ["Folio 1234567/89 was checked by {x}.", "{x} approved folio 1234567/89 today.",
           "Please ask {x} about folio 1234567/89.", "{x} is on leave today."]
for label, make in EXTRA:
    for si, shape in enumerate(LSHAPES):
        for _ in range(40):
            k, w, side = make(staff()); v = f"{k} {w}" if side == "after" else f"{w} {k}"
            x = shape.format(x=v); s0 = len(shape.split("{x}")[0])
            wa, ka = (s0 + len(k) + 1, s0) if side == "after" else (s0, s0 + len(w) + 1)
            assert x[wa : wa + len(w)] == w and x[ka : ka + len(k)] == k
            texts.append(("longer", f"{label}|shape {si + 1}: {shape}", x, wa, len(w), (ka, ka + len(k))))
# (3) A colleague's name beside an ordinary word of BLD-C281's classes, before or after it ("Anita Desai Operations").
OT = ["{} approved folio 1234567/89 today.", "Folio 1234567/89 was checked by {}.", "{} is on leave today."]
for cls, words in W.items():
    for w in (w.replace("~", " ") for w in words):
        for t in OT:
            for shape in ("{k} {w}", "{w} {k}"):
                k = staff(); v = shape.format(k=k, w=w); x = t.format(v); s0 = x.index(v)
                wa = s0 + v.index(w) if shape == "{w} {k}" else s0 + len(k) + 1
                ka = s0 if shape == "{k} {w}" else s0 + len(w) + 1
                assert x[wa : wa + len(w)] == w and x[ka : ka + len(k)] == k
                texts.append(("ordinary", f"{cls}|{shape}", x, wa, len(w), (ka, ka + len(k))))

DIRS = {"colleague": P2, "gap3": P3, "longer": P3, "ordinary": P3}  # the C281 names and words have no colleague: not read
for i, t_ in enumerate(texts):
    grp, cls, x, at, n = t_[:5]
    if grp not in DIRS:
        continue
    d_ = DIRS[grp]
    f = sorted((y.start, y.end) for y in H.find(None, x, gatekeeper=False, directory=d_))
    d = sorted((y.start, y.end) for y in D.detect(x, d_, kfin_domains=[]))
    print(json.dumps([i, grp, cls, x, [at, at + n], f, d, *([list(t_[5])] if len(t_) > 5 else [])], ensure_ascii=False), flush=True)
