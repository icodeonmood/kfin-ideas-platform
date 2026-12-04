"""BLD-A260 (non-negotiable 3): the event and the field names of every worker log call are ones the log policy allows.

`core.logging` refuses a name that looks like text or personal data (`log_rules` in pii/patterns.yaml): in dev and test
the call raises, in UAT and prod the field is dropped. The call is only checked when it runs, so a wrong name on a line
no test reaches stayed until someone met it. BLD-C264 ended "Hide it" with `other_details=`, and the request answered
502 after the detail was hidden.

This test reads the source instead. A name is read from the call itself, from a dict written out in it (`**{"a": 1}`)
or from a dict the same function builds under literal keys (`counts = {...}`, then `**counts`). Anything else fails the
test rather than being skipped: a name built at run time, a logger passed on or kept under another name. The few such
calls that are right stand in `ALLOWED`, each with its reason and with where its names come from, and those names are
checked too. Values are not read here: the logger and the run's own scan (conftest.py) look at them. Pure: no
database, no stack."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, fields
from pathlib import Path

import pytest

from core import logging as klog
from pii.log_rules import event_name_ok, field_is_forbidden

WORKER = Path(__file__).resolve().parents[1]
THE_LOGGER = "core/logging.py"  # it makes the loggers and writes their lines
METHODS = frozenset(n for n, f in vars(klog.Log).items() if callable(f) and not n.startswith("_"))
MAKERS = frozenset({"get_logger", "Log"})
USUAL = frozenset({"log", "logger"})  # a logger's name in its module, so `runs.log.info(...)` is read as well
READS = frozenset(
    {"get", "items", "keys", "values", "copy"}
)  # what may be done with a dict without changing it


@dataclass
class Read:
    """What one file's log calls say."""

    calls: int = 0
    refused: list[str] = field(default_factory=list)  # "file:line name"
    unread: list[tuple[str, int, str]] = field(
        default_factory=list
    )  # file, line, the code that can't be read


def _name(node: ast.AST) -> str:
    """`x` of `x` and of `module.x`."""
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


class Reader:
    def __init__(self, rel: str, source: str) -> None:
        self.rel = rel
        self.out = Read()
        self.tree = ast.parse(source)
        self.parent = {c: p for p in ast.walk(self.tree) for c in ast.iter_child_nodes(p)}
        self.loggers: set[str] = set()
        self.seen: set[ast.Call] = set()  # a call with a choice of level names its logger twice

    def read(self) -> Read:
        nodes = list(ast.walk(self.tree))
        for node in nodes:
            self._maker(node)
        for node in nodes:
            self._use(node)
        return self.out

    def _cannot(self, node: ast.AST, text: str | None = None) -> None:
        self.out.unread.append((self.rel, getattr(node, "lineno", 0), text or ast.unparse(node)))

    def _maker(self, node: ast.AST) -> None:
        """`log = get_logger("x")` names a logger, and `from x import log` brings one in. Any other use of get_logger
        can't be followed."""
        if isinstance(node, ast.ImportFrom | ast.Import):
            for a in node.names:
                if a.name in MAKERS and a.asname not in (None, a.name):
                    self._cannot(node)
                elif isinstance(node, ast.ImportFrom) and a.name in USUAL:
                    self.loggers.add(a.asname or a.name)
            return
        name = _name(node)
        if name not in MAKERS:
            return
        call = self.parent[node]
        if not (isinstance(call, ast.Call) and call.func is node):
            if name == "get_logger":  # `Log` alone may be a type
                self._cannot(node)
            return
        kept = self.parent[call]
        if isinstance(kept, ast.Assign) and all(isinstance(t, ast.Name) for t in kept.targets):
            self.loggers.update(t.id for t in kept.targets if isinstance(t, ast.Name))
        elif isinstance(kept, ast.AnnAssign) and isinstance(kept.target, ast.Name):
            self.loggers.add(kept.target.id)
        elif not self._method_call(call):
            self._cannot(kept if isinstance(kept, ast.expr | ast.stmt) else call)

    def _method_call(self, logger: ast.AST) -> ast.Call | None:
        """The call in `<logger>.info(...)`, or in `(<logger>.info if x else <logger>.warning)(...)`."""
        method = self.parent[logger]
        if not (isinstance(method, ast.Attribute) and method.attr in METHODS):
            return None
        up = self.parent[method]
        if isinstance(up, ast.IfExp) and method is not up.test:
            method, up = up, self.parent[up]
        return up if isinstance(up, ast.Call) and up.func is method else None

    def _use(self, node: ast.AST) -> None:
        """Every use of a logger is a call of one of its methods; those calls are read."""
        kept = isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in self.loggers
        made = isinstance(node, ast.Call) and _name(node.func) in MAKERS  # get_logger("x").info(...)
        elsewhere = (
            isinstance(node, ast.Attribute) and node.attr in USUAL
        )  # runs.log.info(...); or math.log(2)
        if not (kept or made or elsewhere):
            return
        call = self._method_call(node)
        if call is not None:
            self._call(call)
        elif kept:
            up = self.parent[node]
            self._cannot(node, ast.unparse(up) if isinstance(up, ast.expr) else None)

    def _call(self, call: ast.Call) -> None:
        if call in self.seen:
            return
        self.seen.add(call)
        self.out.calls += 1
        if len(call.args) != 1 or isinstance(call.args[0], ast.Starred):
            self._cannot(call)
            return
        events = self._texts(call.args[0])
        if events is None:
            self._cannot(call.args[0])
        for event in events or ():
            if not event_name_ok(event):
                self._refuse(call, event)
        for k in call.keywords:
            names = [k.arg] if k.arg is not None else self._keys(k.value, call)
            if names is None:
                self._cannot(k.value, f"**{ast.unparse(k.value)}")
            for name in names or ():
                if field_is_forbidden(name):
                    self._refuse(call, name)

    def _refuse(self, call: ast.Call, name: str) -> None:
        self.out.refused.append(f"{self.rel}:{call.lineno} {name}")

    @staticmethod
    def _texts(node: ast.expr) -> list[str] | None:
        both = [node.body, node.orelse] if isinstance(node, ast.IfExp) else [node]
        texts = [n.value for n in both if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        return texts if len(texts) == len(both) else None

    def _keys(self, node: ast.expr, at: ast.AST) -> list[str] | None:
        """The keys of a dict written out here, or built under literal keys in the same function."""
        if isinstance(node, ast.Dict):
            keys = [k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            return keys if len(keys) == len(node.keys) else None
        if not isinstance(node, ast.Name):
            return None
        inside: ast.AST | None = at
        while inside is not None and not isinstance(inside, ast.FunctionDef | ast.AsyncFunctionDef):
            inside = self.parent.get(inside)
        if inside is None or node.id in {a.arg for a in ast.walk(inside) if isinstance(a, ast.arg)}:
            return None
        found: list[str] = []
        made = False
        for n in ast.walk(inside):
            if not (isinstance(n, ast.Name) and n.id == node.id):
                continue
            up = self.parent[n]
            if isinstance(n.ctx, ast.Store):
                value = up.value if isinstance(up, ast.Assign | ast.AnnAssign) else None
                written = self._keys(value, at) if isinstance(value, ast.Dict) else None
                if written is None:
                    return None
                found += written
                made = True
            elif isinstance(up, ast.Subscript) and up.value is n:
                if not isinstance(up.ctx, ast.Load):
                    if not (isinstance(up.slice, ast.Constant) and isinstance(up.slice.value, str)):
                        return None
                    found.append(up.slice.value)
            elif not (
                isinstance(up, ast.Return)
                or (isinstance(up, ast.keyword) and up.arg is None)
                or (isinstance(up, ast.Attribute) and up.attr in READS)
            ):
                return None  # given to something that could add a key
        return found if made else None


def _sources() -> list[tuple[str, str]]:
    out = []
    for p in sorted(WORKER.rglob("*.py")):
        rel = p.relative_to(WORKER)
        if not {"tests", ".venv"} & set(rel.parts) and rel.as_posix() != THE_LOGGER:
            out.append((rel.as_posix(), p.read_text(encoding="utf-8")))
    return out


# ---- the calls whose names are made at run time ---------------------------------------------------------------


def _drift_names() -> list[str]:
    from reconcile import Drift

    return [f"{k}_count" for k in Drift().counts()]


def _rebuild_names() -> list[str]:
    from similar.reembed import Counts

    return [f.name for f in fields(Counts)]


def _alerts() -> tuple[list[str], list[str]]:
    """The actions and the keys in learning/reports.py's calls of its own `_alert`."""
    tree = ast.parse((WORKER / "learning/reports.py").read_text(encoding="utf-8"))
    actions, keys = [], []
    for call in ast.walk(tree):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "_alert":
            _, action, after = call.args
            assert isinstance(action, ast.Constant) and isinstance(after, ast.Dict), ast.unparse(call)
            actions.append(str(action.value))
            for k in after.keys:
                assert isinstance(k, ast.Constant), ast.unparse(call)
                keys.append(str(k.value))
    return actions, keys


@dataclass(frozen=True)
class Allowed:
    file: str
    code: str  # as `Reader` writes it
    reason: str
    names: Callable[[], Iterable[str]]
    ok: Callable[[str], bool] = lambda name: not field_is_forbidden(name)


ALLOWED = (
    Allowed(
        "reconcile/__init__.py",
        "**{f'{k}_count': v for k, v in counts.items()}",
        "The counts of one Drift, each with _count after its name.",
        _drift_names,
    ),
    Allowed(
        "similar/reembed.py",
        "**asdict(counts)",
        "The numbers of one Counts: its own fields, the same in the log and in the audit row.",
        _rebuild_names,
    ),
    Allowed(
        "learning/reports.py",
        "**{k: v for k, v in after.items() if isinstance(v, (int, float, str))}",
        "_alert logs what it audits; every call of it in the file writes its keys out.",
        lambda: _alerts()[1],
    ),
    Allowed(
        "learning/reports.py",
        "action",
        "_alert's event is the audit row's action; every call of it in the file writes it out.",
        lambda: _alerts()[0],
        event_name_ok,
    ),
)


def _same(a: str, b: str) -> bool:
    """The same code, whatever quotes this Python's `ast.unparse` picks."""
    return a == b or ast.dump(ast.parse(f"f({a})")) == ast.dump(ast.parse(f"f({b})"))


def _allowed(file: str, code: str) -> Allowed | None:
    return next((a for a in ALLOWED if a.file == file and _same(a.code, code)), None)


# ---- the tests ------------------------------------------------------------------------------------------------


def test_bld_a260_every_worker_log_call_uses_names_the_policy_allows() -> None:
    reads = [Reader(rel, source).read() for rel, source in _sources()]
    refused = [r for read in reads for r in read.refused]
    unread = [f"{f}:{n} {c}" for read in reads for f, n, c in read.unread if _allowed(f, c) is None]
    assert sum(read.calls for read in reads) > 200  # it does read them: 242 when it was written
    assert refused == [], (
        "refused by log_rules (pii/patterns.yaml): use a name such as other_copies or note_count"
    )
    assert unread == [], "write the names out in the call, or add it to ALLOWED with the reason"


def test_bld_a260_the_allowed_calls_are_there_and_their_names_pass_too() -> None:
    unread = {(f, c) for rel, source in _sources() for f, _, c in Reader(rel, source).read().unread}
    for a in ALLOWED:
        assert any(f == a.file and _same(a.code, c) for f, c in unread), (
            f"no longer needed: {a.file} {a.code}"
        )
        names = list(a.names())
        assert names and [n for n in names if not a.ok(n)] == [], a.file
        assert a.reason


HEAD = 'from core.logging import get_logger\nlog = get_logger("x")\n'


@pytest.mark.parametrize(
    ("code", "names"),
    [
        # BLD-C264 at 0e6b58b9, hide/desk.py: "Hide it" answered 502 in dev and test after the hide was stored.
        (
            'log.info(\n    "hide.rehidden", idea_id=i, hidden_id=h, other_details=len(o), other_copies=c\n)',
            ["other_details"],
        ),
        ('log.error("draft.failed", reason="x", idea_id=i)', ["reason"]),
        ('log.info("Saved the idea", idea_id=i)', ["Saved the idea"]),
        ('log.info("a.b" if x else "Not an event")', ["Not an event"]),
        ('log.info("a.b", **{"title": t, "n": 1})', ["title"]),
        ('def f():\n    c = {"n": 1}\n    c["summary"] = 2\n    log.info("a.b", **c)', ["summary"]),
        ('async def f():\n    c = {"answers": 1}\n    log.info("a.b", **c)\n    return c', ["answers"]),
        ('get_logger("y").warning("a.b", email=e)', ["email"]),
        ('runs.log.exception("a.b", prompt=p)', ["prompt"]),
        ('(log.warning if slow else log.info)("a.b", body=b)', ["body"]),
        ('from draft.runs import log as theirs\ntheirs.debug("a.b", note=n)', ["note"]),
    ],
)
def test_bld_a260_a_refused_name_is_found(code: str, names: list[str]) -> None:
    read = Reader("x.py", HEAD + code).read()
    assert [r.split(" ", 1)[1] for r in read.refused] == names and read.unread == []


@pytest.mark.parametrize(
    "code",
    [
        'log.info("a.b", **fields)',
        'log.info("a.b", **made())',
        'log.info("a.b", **{key: 1})',
        'log.info("a.b", **{"n": 1, **more})',
        'def f(c):\n    log.info("a.b", **c)',
        'def f():\n    c = made()\n    log.info("a.b", **c)',
        'def f():\n    c = {"n": 1}\n    c[key] = 2\n    log.info("a.b", **c)',
        'def f():\n    c = {"n": 1}\n    c.update(more)\n    log.info("a.b", **c)',
        'def f():\n    c = {"n": 1}\n    c |= more\n    log.info("a.b", **c)',
        'def f():\n    c = {"n": 1}\n    fill(c)\n    log.info("a.b", **c)',
        "log.info(event)",
        'log.info(f"a.{b}")',
        'log.info("a.b" if x else y)',
        "log.info(*args)",
        "say = log.info",
        "say = log.info if quiet else log.warning",
        "other = log",
        "run(log)",
        'getattr(log, level)("a.b")',
        'loggers = {"a": get_logger("a")}',
        'run(get_logger("a"))',
        "make = get_logger",
        "from core.logging import get_logger as make",
    ],
)
def test_bld_a260_what_cannot_be_read_fails_and_is_not_skipped(code: str) -> None:
    assert Reader("x.py", HEAD + code).read().unread != []


def test_bld_a260_a_call_in_order_passes() -> None:
    code = (
        'import math\nfrom core.logging import Log\nx = math.log(2)\nkept: Log = get_logger("y")\n'
        'kept.info("a.b")\ndef f():\n    c: dict = {"n": 1}\n    log.info("a.b", idea_id=i, **c, **{"m": c["n"]})\n'
    )
    read = Reader("x.py", HEAD + code).read()
    assert (read.calls, read.refused, read.unread) == (2, [], [])
