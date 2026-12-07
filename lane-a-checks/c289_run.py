"""Lane A, for lane C's BLD-C289 ask (the fast next save, lane E's W-740), on ONE build: the worker dir given. Run it on
fc9837fc and on 24606d10; `c289_cmp.py` compares the two outputs. Made-up names and words only. args: worker dir, mode
  corpus  every text of c269_run.py's corpus (seed 2690), one JSON line each: [i, n1 (the first save), n2 (the next save:
          `known` = n1's values with `names_in`, as `core.known_values`), n3 (n1's values carried), n4 (a harder next save:
          n2's `known` and 40 values hidden in other texts of the corpus, drawn by the text's number), and the masked copy of
          each (`core.layout`)]. A find is [start, end, kind, value, found_by, carried].
  sheets  made-up long sheets: the first save and the next save of each, timed, with a digest of the finds and the copy."""
import hashlib, json, os, random, sys, time

here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "c269_run.py"), encoding="utf-8").read()
worker, mode = os.path.abspath(sys.argv[1]), sys.argv[2]
sys.argv = [sys.argv[0], worker, "2690", "corpus"]
ns: dict = {"__name__": "c269_corpus"}
exec(compile(src[: src.index('if mode == "dry":')], "c269_run.py", "exec"), ns)  # the corpus, the directory, `read`
H, texts, DIR, read, next_known, G1, S1, cap = (ns[k] for k in ("H", "texts", "DIR", "read", "next_known", "G1", "S1", "cap"))
assert os.path.abspath(H.__file__).startswith(worker), (H.__file__, worker)
out = lambda *a: print(json.dumps(a, ensure_ascii=False), flush=True)  # noqa: E731
try:
    from hide.core import layout
except Exception as gone:  # noqa: BLE001
    raise SystemExit(f"core.layout did not import: {type(gone).__name__}")
out("build", os.path.relpath(H.__file__, worker), "C289 _Read", hasattr(H, "_Read"), "texts", len(texts))
if os.environ.get("A_SMOKE"):  # a quick local look only; CI reads everything
    texts = texts[:: max(1, len(texts) // 60)]


def rows(fs):
    return [[f.start, f.end, f.kind, f.value, f.found_by, bool(getattr(f, "carried", False))] for f in fs]


def copy(x, fs):
    return layout(x, [{"span_start": f.start, "span_end": f.end, "state": "hidden", "masked": H.mask(f.kind, f.value)} for f in fs])[0]


def find(x, **k):
    return H.find(None, x, gatekeeper=False, directory=DIR, **k)


if mode == "corpus":
    first = [read(x, DIR) for _, _, x, _ in texts]
    pool = sorted({(f.value, f.kind, f.found_by) for fs in first for f in fs})
    out("values hidden in the corpus' first saves", len(pool))
    for i, ((grp, cls, x, labels), n1) in enumerate(zip(texts, first, strict=True)):
        k = next_known(n1)
        n2 = read(x, DIR, k)
        n3 = find(x, carried=k)
        more = dict(k)
        for v, kind, by in random.Random(i).sample(pool, min(40, len(pool))):
            more.setdefault(v, (kind, by))
        n4 = read(x, DIR, more)
        out(i, *(rows(n) for n in (n1, n2, n3, n4)), *(copy(x, n) for n in (n1, n2, n3, n4)))
    sys.exit(0)

assert mode == "sheets"
r = random.Random(289)
made = lambda: f"{cap(r.choice(G1))} {cap(r.choice(S1))}"  # noqa: E731


def sheet(names, phone):
    return "".join(f"{n}\t{9876500000 + i}\n" if phone(i) else f"{n}\tpaid\n" for i, n in enumerate(names))


SIZES = [int(s) for s in os.environ.get("A_SHEETS", "1000,5000,20000").split(",")]
for n in SIZES:
    diff = [made() for _ in range(n)]
    half = diff[: n // 2]
    for label, text in (
        (f"{n:,} different names, each with a phone", sheet(diff, lambda i: True)),
        (f"{n // 2:,} customers with a phone, then each said again with none", sheet(half + half, lambda i, h=len(half): i < h)),
    ):
        t0 = time.perf_counter()
        n1 = read(text, DIR)
        t1 = time.perf_counter()
        k = next_known(n1)
        n2 = read(text, DIR, k)
        t2 = time.perf_counter()
        digest = lambda fs: hashlib.sha256(json.dumps(rows(fs)).encode()).hexdigest()[:16]  # noqa: E731
        out("sheet", label, len(text), "first save s", round(t1 - t0, 2), "next save s", round(t2 - t1, 2),
            "finds", len(n1), len(n2), "digest first", digest(n1), "next", digest(n2),
            "copy next", hashlib.sha256(copy(text, n2).encode()).hexdigest()[:16])  # fmt: skip
