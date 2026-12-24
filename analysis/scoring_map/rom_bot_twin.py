"""The lean bot's own source (docs/ROM_BOT_PLAN.md step 3): bot.py with every switch of the lean trial (rom_bot_trial.py)
set for good and the code that can then never run left out. The start of the ROM bot's Python twin.

make OUT.py: the switches are the Bot's attributes that nothing changes after __init__ (True, False, None, the version);
  ifs, ands, ors and comparisons of them are worked out, unused methods dropped. Numbers stay under their names.
same TWIN.py FIRST GAMES [bot|cpu]: whole games by the lean trial, the twin beside it on the same frames with its
  own copy of the random draws: the buttons must be the same on every frame."""
import ast
import importlib.util

import sys
from pathlib import Path

import rom_bot_trial as T
import bot as B

SIMPLE = (bool, type(None))


def switches():
    b = B.Bot(0, B.DEFAULT_VERSION)
    T.Trial(b, "lean")
    b.__dict__.pop("read", None)
    tree = ast.parse(Path(B.__file__).read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Bot")
    moved = set()
    for f in cls.body:
        if isinstance(f, ast.FunctionDef) and f.name != "__init__":
            moved |= {n.attr for n in ast.walk(f) if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del))}
            for n in ast.walk(f):                    # self.x[...] = and self.x.append are changes of its value, not switches
                if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "setattr":
                    raise SystemExit("setattr in " + f.name)
    fixed = {k: v for k, v in vars(b).items() if k not in moved and (isinstance(v, SIMPLE) or k == "version")}
    assert not b.nn105                               # changed only inside code that needs it on
    fixed["nn105"] = False
    return tree, cls, fixed, set(vars(b))


class Fold(ast.NodeTransformer):
    def __init__(self, fixed, known):
        self.fixed, self.known = fixed, known

    def const(self, n):
        return isinstance(n, ast.Constant)

    def visit_Attribute(self, n):
        self.generic_visit(n)
        if isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name) and n.value.id == "self" and n.attr in self.fixed:
            return ast.Constant(self.fixed[n.attr])
        return n

    def visit_Name(self, n):                         # the bot sets some of its numbers when it is made: looked up there
        return ast.Attribute(ast.Name("B", ast.Load()), n.id, ast.Load()) if isinstance(n.ctx, ast.Load) and n.id.isupper() \
            and hasattr(B, n.id) else n

    def visit_Call(self, n):
        self.generic_visit(n)
        f = n.func
        if getattr(f, "id", "") in ("getattr", "hasattr") and getattr(n.args[0], "id", "") == "self" and self.const(n.args[1]):
            k = n.args[1].value
            if f.id == "getattr" and k in self.fixed:
                return ast.Constant(self.fixed[k])
        return n

    def visit_Compare(self, n):
        self.generic_visit(n)
        if len(n.ops) == 1 and self.const(n.left):
            r = n.comparators[0]
            if self.const(r) or isinstance(r, (ast.Tuple, ast.List, ast.Set)) and all(map(self.const, r.elts)):
                return ast.Constant(eval(compile(ast.Expression(ast.fix_missing_locations(n)), "", "eval")))
        return n

    def visit_UnaryOp(self, n):
        self.generic_visit(n)
        if isinstance(n.op, ast.Not) and self.const(n.operand):
            return ast.Constant(not n.operand.value)
        return n

    def visit_BoolOp(self, n):
        self.generic_visit(n)
        stop = isinstance(n.op, ast.Or)              # the value that ends it: true for or, false for and
        out = []
        for i, v in enumerate(n.values):
            if self.const(v):
                if bool(v.value) == stop:
                    out.append(v)
                    break
                if i < len(n.values) - 1:
                    continue
            out.append(v)
        return out[0] if len(out) == 1 else ast.BoolOp(n.op, out)

    def visit_IfExp(self, n):
        self.generic_visit(n)
        return (n.body if n.test.value else n.orelse) if self.const(n.test) else n

    def visit_If(self, n):
        self.generic_visit(n)
        if self.const(n.test):
            return n.body if n.test.value else n.orelse
        if not n.body:
            n.body = [ast.Pass()]
        return n

    def generic_visit(self, n):
        super().generic_visit(n)
        for name in ("body", "orelse", "finalbody"):
            v = getattr(n, name, None)
            if isinstance(v, list) and v and isinstance(v[0], ast.stmt):
                for i, s in enumerate(v):
                    if isinstance(s, (ast.Return, ast.Continue, ast.Break, ast.Raise)):
                        del v[i + 1:]
                        break
            if name == "body" and v == [] and isinstance(n, (ast.FunctionDef, ast.If, ast.For, ast.While, ast.With)):
                n.body = [ast.Pass()]
        return n


def make(out):
    tree, cls, fixed, known = switches()
    fold = Fold(fixed, known)
    for f in cls.body:
        if isinstance(f, ast.FunctionDef) and f.name != "__init__":
            fold.visit(f)
            if f.body and isinstance(f.body[0], ast.Expr) and isinstance(f.body[0].value, ast.Constant):
                f.body = f.body[1:] or [ast.Pass()]
    methods = {f.name: f for f in cls.body if isinstance(f, ast.FunctionDef)}
    keep, todo = set(), ["__init__", "step", "read"]
    while todo:
        k = todo.pop()
        if k in keep or k not in methods:
            continue
        keep.add(k)
        if k != "__init__":
            todo += [n.attr for n in ast.walk(methods[k]) if isinstance(n, ast.Attribute)]
    keep.discard("__init__")
    cls.name, cls.bases = "Twin", [ast.Attribute(ast.Name("B", ast.Load()), "Bot", ast.Load())]
    cls.body = [f for f in cls.body if isinstance(f, ast.FunctionDef) and f.name in keep]
    src = ast.unparse(ast.fix_missing_locations(ast.Module([cls], [])))
    Path(out).write_text('"""The lean bot, made by rom_bot_twin.py make: do not edit."""\nimport bot as B\n'
                         "from bot import rec, pad, dir_to, math\n\n\n" + src + "\n", encoding="utf-8")
    n = sum(isinstance(x, ast.stmt) for x in ast.walk(cls))
    print(len(fixed), "switches set;", len(cls.body), "methods,", n, "statements,", len(src.splitlines()), "lines")


def same(path, first, games, foe="bot"):
    import bot_run as R
    from bot_level_test import Quiet
    from emu import Emu
    from paths import WORK
    T.lowload.gentle()
    spec = importlib.util.spec_from_file_location("twin", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    e, own, tot = Emu(R.RETAIL), R.Bot, [0, 0]

    class Pair:
        def __init__(self, team, v):
            self.a = T.Trial(own(team, v), "lean")
            self.b = T.Trial(mod.Twin(team, v), "lean")

        def __getattr__(self, k):
            return getattr(self.a, k)

        def step(self, e):
            y = self.b.step(e)
            x = self.a.step(e)
            tot[0] += 1
            if list(x) != list(y):
                tot[1] += 1
                if tot[1] <= 5:
                    print("  differ at decision", tot[0], x, y, self.a.bot.phase, self.b.bot.phase, flush=True)
            return x
    for n in range(first, first + games):
        seed, side = (n // 2, n % 2) if foe == "bot" else (n, 0)
        R.Bot = lambda team, v: Quiet(Pair(team, v) if team == side else own(team, v))
        r = R.play(e, (WORK / f"bot_start_{seed % 16:02d}.state").read_bytes(), 0x9E3779B1 * (seed + 1) & 0xFFFFFFFF,
                   home=R.VERSION, away=R.VERSION if foe == "bot" else None)
        print("game", n, "against the", foe, r["score"], "decisions", tot[0], "different", tot[1], flush=True)


if __name__ == "__main__":
    a = sys.argv
    make(a[2]) if a[1] == "make" else same(a[2], int(a[3]), int(a[4]), *a[5:])
