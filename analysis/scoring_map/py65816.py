"""A small compiler from a few lines' worth of Python to the 65816, for the SNES ROM bot (docs/ROM_BOT_PLAN.md step 8): the brain
(romhacks/rombot94s/brain.py) is one file that runs as Python in the harness and as machine code on the SA-1.

The subset: module variables, constants, tables and arrays declared with the calls below; functions without recursion; if / while / for in
range / return / break / continue; + - & | ^ << >> *, comparisons, and / or / not, a if c else b; abs, min, max, s16. Everything is a signed
16-bit word except a product and what is added to one (32 bits, "long"): a long can be compared, negated, shifted down (then a word) or kept in
a local declared `x: "long"`. s * something, s the way it attacks (1 or -1), stays a word. Locals have fixed places, shared by functions
that are never active together. Products use the SA-1's arithmetic unit ($2250-$2309).

  load(path, checked=False)      the module as Python; checked: a word that wouldn't fit 16 bits raises an error
  Compiler(path).build(ram, game, org) -> code (bytes), symbols, where the absolute jsr operands are (to move the code)"""
import ast
import types

OPS = dict(lda_i=0xA9, lda_a=0xAD, lda_x=0xBD, lda_l=0xAF, lda_lx=0xBF, lda_s=0xA3, sta_a=0x8D, sta_x=0x9D, sta_l=0x8F, stz_a=0x9C,
           ldx_i=0xA2, ldx_a=0xAE, stx_a=0x8E, ldy_a=0xAC, ldy_i=0xA0, adc_i=0x69, adc_a=0x6D, adc_x=0x7D, adc_s=0x63, sbc_i=0xE9, sbc_a=0xED,
           sbc_x=0xFD, sbc_s=0xE3, and_i=0x29, and_a=0x2D, and_x=0x3D, and_s=0x23, ora_i=0x09, ora_a=0x0D, ora_x=0x1D, ora_s=0x03,
           eor_i=0x49, eor_a=0x4D, eor_x=0x5D, eor_s=0x43, cmp_i=0xC9, cmp_a=0xCD, cmp_x=0xDD, cmp_s=0xC3, inc_a=0xEE, dec_a=0xCE,
           lsr_a=0x4E, ror_a=0x6E, asl_a=0x0E, rol_a=0x2E, clc=0x18, sec=0x38, pha=0x48, pla=0x68, phx=0xDA, plx=0xFA, ply=0x7A, tax=0xAA,
           txa=0x8A, tay=0xA8, tya=0x98, inc=0x1A, dec=0x3A, dex=0xCA, dey=0x88, asl=0x0A, lsr=0x4A, ror=0x6A, rol=0x2A, xba=0xEB,
           nop=0xEA, rts=0x60, sep=0xE2, rep=0xC2)
SIZE = dict(i=2, a=2, x=2, s=1, l=3, lx=3)
BR = dict(bpl=0x10, bmi=0x30, bvc=0x50, bvs=0x70, bcc=0x90, bcs=0xB0, bne=0xD0, beq=0xF0)
INV = dict(bpl="bmi", bmi="bpl", bvc="bvs", bvs="bvc", bcc="bcs", bcs="bcc", bne="beq", beq="bne")


# ---- the brain as Python

class _Decl:
    pass


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def table(*v):
    return tuple(v)


def var(kind="state"):
    return 0


def words(n, kind="now"):
    return [0] * n


def _w(v):
    if not -32768 <= v <= 32767:
        raise OverflowError(f"{v} in 16 bits")
    return v


def _c(a, b, op):
    """A comparison of words: the ROM subtracts and looks at the sign, so the difference must fit too."""
    _w(a - b)
    _w(a - b - 1)
    return dict(Lt=a < b, Gt=a > b, LtE=a <= b, GtE=a >= b, Eq=a == b, NotEq=a != b)[op]


def load(path, checked=False):
    c = Compiler(path)
    m = types.ModuleType("rombot_brain")
    m._w, m._c = _w, _c
    tree = Checked(c).visit(ast.parse(c.text)) if checked else c.tree
    exec(compile(ast.fix_missing_locations(tree), str(path), "exec"), m.__dict__)
    return m


class Checked(ast.NodeTransformer):
    def __init__(self, c):
        self.c = c

    def visit_FunctionDef(self, f):
        self.c.enter(f)
        if f.name in HAND:
            return f
        f.body = [self.visit(b) for b in f.body]
        return f

    def visit_BinOp(self, e):
        w = self.c.fn is not None and self.c.const(e) is None and self.c.kind(e) == "w" and isinstance(e.op, (ast.Add, ast.Sub, ast.LShift, ast.RShift))
        self.generic_visit(e)
        return ast.Call(ast.Name("_w", ast.Load()), [e], []) if w else e

    def visit_Compare(self, e):
        w = self.c.fn is not None and "long" not in (self.c.kind(e.left), self.c.kind(e.comparators[0]))
        self.generic_visit(e)
        return ast.Call(ast.Name("_c", ast.Load()), [e.left, e.comparators[0], ast.Constant(type(e.ops[0]).__name__)], []) if w else e

    def visit_AnnAssign(self, a):
        return ast.Assign([a.target], self.visit(a.value))


HAND = ("udiv", "umod", "nn_find", "nn_begin", "nn_next")


# ---- the assembler

class Asm:
    def __init__(self):
        self.items, self.n = [], 0

    def label(self):
        self.n += 1
        return f".{self.n}"

    def at(self, name):
        self.items.append(("lab", name))

    def op(self, name, v=None):
        k = name.partition("_")[2]
        b = bytes([OPS[name]])
        self.items.append(("b", b if v is None else b + (v & (1 << 8 * SIZE[k]) - 1).to_bytes(SIZE[k], "little")))

    def raw(self, *b):
        self.items.append(("b", bytes(b)))

    def br(self, op, lab):
        self.items.append(("br", op, lab))

    def jmp(self, lab):
        self.items.append(("jmp", None, lab))

    def jsr(self, lab):
        self.items.append(("jsr", None, lab))

    def link(self, org):
        items = [i for i in self.items]
        far = set()
        while True:
            at, pos = {}, 0
            size = []
            for n, i in enumerate(items):
                if i[0] == "lab":
                    at[i[1]] = pos
                z = 0 if i[0] == "lab" else len(i[1]) if i[0] == "b" else 3 if i[0] == "jsr" else (5 if n in far else 2) if i[0] == "br" else 3 if n in far else 2
                size.append((pos, z))
                pos += z
            new = {n for n, i in enumerate(items) if i[0] in ("br", "jmp") and n not in far and not -128 <= at[i[2]] - size[n][0] - 2 <= 127}
            if not new:
                break
            far |= new
        out, rel = bytearray(), []
        for n, i in enumerate(items):
            p = size[n][0]
            if i[0] == "b":
                out += i[1]
            elif i[0] == "jsr":
                rel.append(p + 1)
                out += b"\x20" + (org + at[i[2]] & 0xFFFF).to_bytes(2, "little")
            elif i[0] == "br" and n in far:
                out += bytes([BR[INV[i[1]]], 3, 0x82]) + (at[i[2]] - p - 5 & 0xFFFF).to_bytes(2, "little")
            elif i[0] == "br":
                out += bytes([BR[i[1]], at[i[2]] - p - 2 & 255])
            elif i[0] == "jmp":
                out += b"\x82" + (at[i[2]] - p - 3 & 0xFFFF).to_bytes(2, "little") if n in far else bytes([0x80, at[i[2]] - p - 2 & 255])
        return bytes(out), at, rel


# ---- the compiler

class Compiler:
    def __init__(self, path):
        self.text = open(path, encoding="utf-8").read()
        self.tree = ast.parse(self.text)
        self.consts, self.tables, self.vars, self.arrays, self.funcs, self.fn = {}, {}, {}, {}, {}, None
        for n in self.tree.body:
            if isinstance(n, ast.FunctionDef):
                self.funcs[n.name] = n
            elif isinstance(n, ast.Assign):
                t = n.targets[0]
                names = [x.id for x in t.elts] if isinstance(t, ast.Tuple) else [t.id]
                vals = [n.value.elt] * len(names) if isinstance(n.value, ast.GeneratorExp) else n.value.elts if isinstance(n.value, ast.Tuple) else [n.value]
                assert len(names) == len(vals), names
                for a, v in zip(names, vals):
                    f = v.func.id if isinstance(v, ast.Call) else None
                    args = [x.value if isinstance(x, ast.Constant) else self.const(x) for x in v.args] if f else ()
                    if f == "table":
                        self.tables[a] = args
                    elif f == "var":
                        self.vars[a] = args[0] if args else "state"
                    elif f == "words":
                        self.arrays[a] = (args[0], args[1] if len(args) > 1 else "now")
                    else:
                        self.consts[a] = self.const(v)
                        assert self.consts[a] is not None, a
        self.info = {f: self.locals_of(d) for f, d in self.funcs.items()}

    def locals_of(self, d):
        kinds = {a.arg: "long" if a.annotation else "w" for a in d.args.args}
        glob = {n for x in ast.walk(d) if isinstance(x, ast.Global) for n in x.names}
        for x in ast.walk(d):
            if isinstance(x, ast.AnnAssign):
                kinds[x.target.id] = "long"
            elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store) and x.id not in glob:
                assert x.id not in self.vars and x.id not in self.consts, f"{d.name}: {x.id} hides a name of the module's"
                kinds.setdefault(x.id, "w")
        return kinds

    def enter(self, d):
        self.fn, self.loc = d.name, self.info[d.name]

    # ---- what an expression is

    def const(self, e):
        if isinstance(e, ast.Constant) and isinstance(e.value, int):
            return int(e.value)
        if isinstance(e, ast.Name):
            return self.consts.get(e.id)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
            v = self.const(e.operand)
            return None if v is None else -v
        if isinstance(e, ast.BinOp):
            a, b = self.const(e.left), self.const(e.right)
            if a is None or b is None:
                return None
            return {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.LShift: lambda: a << b, ast.RShift: lambda: a >> b,
                    ast.BitAnd: lambda: a & b, ast.BitOr: lambda: a | b, ast.BitXor: lambda: a ^ b}[type(e.op)]()
        return None

    def kind(self, e):
        if self.const(e) is not None:
            return "w"
        if isinstance(e, ast.Name):
            return self.loc.get(e.id, "w")
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
            return self.kind(e.operand)
        if isinstance(e, ast.BinOp):
            if isinstance(e.op, ast.Mult):
                return "w" if self.sign(e) else "long"
            if isinstance(e.op, (ast.Add, ast.Sub)):
                return "long" if "long" in (self.kind(e.left), self.kind(e.right)) else "w"
            return "w"
        if isinstance(e, ast.Call) and e.func.id == "abs":
            return self.kind(e.args[0])
        return "w"

    @staticmethod
    def sign(e):
        return isinstance(e.left, ast.Name) and e.left.id == "s"

    # ---- places

    def place(self, name):
        if name in self.loc:
            return self.addr[self.fn, name]
        if name in self.vars:
            return self.addr[name]
        raise NameError(f"{self.fn}: {name}")

    def temp(self, n=1):
        self.temps[self.fn] = self.temps.get(self.fn, 0) + n
        return self.addr_t.get(self.fn, 0) + 2 * (self.temps[self.fn] - n)

    def direct(self, e):
        """An operand that needs no work: ("i", value), ("a", address) or, X already at its index, ("x", address)."""
        v = self.const(e)
        if v is not None:
            return "i", v
        if isinstance(e, ast.Name) and self.kind(e) == "w":
            return "a", self.place(e.id)
        if isinstance(e, ast.Subscript) and e.value.id in self.arrays:
            i = self.const(e.slice)
            if i is not None:
                return "a", self.addr[e.value.id] + 2 * i
            if isinstance(e.slice, ast.Name) and self.xk == self.place(e.slice.id):
                return "x", self.addr[e.value.id]
        return None

    # ---- code

    def o(self, name, v=None):
        if name in ("tax", "plx", "ldx_i", "ldx_a", "dex"):
            self.xk = None
        self.a.op(name, v)

    def lab(self, l):
        self.xk = None
        self.a.at(l)

    def w(self, e):
        """e, a word, into A."""
        d = self.direct(e)
        if d:
            return self.o("lda_" + d[0], d[1])
        if isinstance(e, ast.Subscript):
            if isinstance(e.slice, ast.Name) and e.value.id in self.arrays:
                k = self.place(e.slice.id)
                self.o("lda_a", k)
                self.o("asl")
                self.o("tax")
                self.xk = k
                return self.o("lda_x", self.addr[e.value.id])
            self.w(e.slice)
            self.o("asl")
            self.o("tax")
            if e.value.id in self.arrays:
                return self.o("lda_x", self.addr[e.value.id])
            self.fix.append((len(self.a.items), e.value.id))
            return self.o("lda_lx", 0)
        if isinstance(e, ast.UnaryOp):
            if isinstance(e.op, ast.USub):
                if self.kind(e) == "long":
                    return self.l(e)
                self.w(e.operand)
                self.o("eor_i", -1)
                return self.o("inc")
            return self.truth(e)
        if isinstance(e, (ast.Compare, ast.BoolOp)):
            return self.truth(e)
        if isinstance(e, ast.IfExp):
            yes, no, end = self.a.label(), self.a.label(), self.a.label()
            self.cond(e.test, yes, no, yes)
            self.lab(yes)
            self.w(e.body)
            self.a.jmp(end)
            self.lab(no)
            self.w(e.orelse)
            return self.lab(end)
        if isinstance(e, ast.Call):
            return self.call(e)
        assert isinstance(e, ast.BinOp), ast.dump(e)
        op = type(e.op)
        if self.kind(e) == "long":
            return self.l(e)                         # its low word
        if op is ast.Mult:                           # s * x
            self.w(e.right)
            self.o("ldy_a", self.place("s"))
            end = self.a.label()
            self.a.br("bpl", end)
            self.o("eor_i", -1)
            self.o("inc")
            return self.a.at(end)
        if op is ast.LShift:
            self.w(e.left)
            for _ in range(self.const(e.right)):
                self.o("asl")
            return
        if op is ast.RShift:
            n = self.const(e.right)
            if self.kind(e.left) == "long":
                if n == 8 and isinstance(e.left, ast.BinOp) and isinstance(e.left.op, ast.Mult):
                    self.mul(e.left)
                    return self.o("lda_l", 0x2307)
                self.l(e.left)
                t = self.temp(2)
                self.o("sta_a", t)
                self.o("stx_a", t + 2)
                self.o("lda_a", t + n // 8)
                if n % 8:                            # the byte above comes down through t
                    m = t + 2 if n < 8 else t + 3
                    for _ in range(n % 8):
                        self.o("lsr_a", m)
                        self.o("ror")
                return
            self.w(e.left)
            if n == 8:
                self.o("xba")
                self.o("and_i", 255)
                end = self.a.label()
                self.o("cmp_i", 128)
                self.a.br("bcc", end)
                self.o("ora_i", 0xFF00)
                return self.a.at(end)
            for _ in range(n):
                self.o("cmp_i", 0x8000)
                self.o("ror")
            return
        name, pre = {ast.Add: ("adc", "clc"), ast.Sub: ("sbc", "sec"), ast.BitAnd: ("and", None), ast.BitOr: ("ora", None), ast.BitXor: ("eor", None)}[op]
        if op is not ast.Sub and self.direct(e.left) and not self.direct(e.right):
            e = ast.BinOp(e.right, e.op, e.left)
        self.w(e.left)
        d = self.direct(e.right)
        if d:
            if op in (ast.Add, ast.Sub) and d in (("i", 1), ("i", -1)):
                return self.o("inc" if (op is ast.Add) == (d[1] == 1) else "dec")
            if pre:
                self.o(pre)
            return self.o(f"{name}_{d[0]}", d[1])
        self.o("pha")
        self.w(e.right)
        if op is ast.Sub:
            self.o("eor_i", -1)
            self.o("sec")
            self.o("adc_s", 1)
        else:
            if pre:
                self.o(pre)
            self.o(name + "_s", 1)
        self.o("ply")

    def truth(self, e):
        yes, no, end = self.a.label(), self.a.label(), self.a.label()
        self.cond(e, yes, no, yes)
        self.lab(yes)
        self.o("lda_i", 1)
        self.a.jmp(end)
        self.lab(no)
        self.o("lda_i", 0)
        self.lab(end)

    def mul(self, e):
        for x in (e.left, e.right):
            assert self.kind(x) == "w", f"{self.fn}: a product of a long: {ast.unparse(e)}"
        l, r = e.left, e.right
        if self.direct(l) and not self.direct(r):
            l, r = r, l
        self.w(l)
        if self.direct(r):
            self.o("sta_l", 0x2251)
            self.w(r)
        else:
            self.o("pha")
            self.w(r)
            self.o("tax")
            self.o("pla")
            self.o("sta_l", 0x2251)
            self.o("txa")
        self.o("sta_l", 0x2253)
        self.o("nop")

    def l(self, e):
        """e, a long, into A (low) and X (high)."""
        if self.kind(e) == "w":
            v = self.const(e)
            if v is not None:
                self.o("ldx_i", v >> 16)
                return self.o("lda_i", v)
            self.w(e)
            end = self.a.label()
            self.o("ldx_i", 0)
            self.o("cmp_i", 0x8000)
            self.a.br("bcc", end)
            self.o("dex")
            return self.lab(end)
        if isinstance(e, ast.Name):
            self.o("ldx_a", self.place(e.id) + 2)
            return self.o("lda_a", self.place(e.id))
        if isinstance(e, ast.UnaryOp):
            self.l(e.operand)
            return self.neg_l()
        if isinstance(e, ast.Call):                  # abs
            self.l(e.args[0])
            end = self.a.label()
            self.a.raw(0xE0, 0x00, 0x80)             # cpx #$8000
            self.a.br("bcc", end)
            self.neg_l()
            return self.lab(end)
        if isinstance(e.op, ast.Mult):
            self.mul(e)
            self.o("lda_l", 0x2308)
            self.o("tax")
            return self.o("lda_l", 0x2306)
        self.l(e.left)
        t = self.temp(2)
        self.o("sta_a", t)
        self.o("stx_a", t + 2)
        self.l(e.right)
        if isinstance(e.op, ast.Sub):
            self.neg_l()
        self.o("clc")
        self.o("adc_a", t)
        self.o("tay")
        self.o("txa")
        self.o("adc_a", t + 2)
        self.o("tax")
        self.o("tya")

    def neg_l(self):
        self.o("eor_i", -1)
        self.o("clc")
        self.o("adc_i", 1)
        self.o("tay")
        self.o("txa")
        self.o("eor_i", -1)
        self.o("adc_i", 0)
        self.o("tax")
        self.o("tya")

    def call(self, e):
        f = e.func.id
        if f == "s16":
            return self.w(e.args[0])
        if f == "abs":
            self.w(e.args[0])
            end = self.a.label()
            self.o("tay")
            self.a.br("bpl", end)
            self.o("eor_i", -1)
            self.o("inc")
            return self.a.at(end)
        if f in ("min", "max"):
            t = self.temp(2)
            self.w(e.args[0])
            self.o("sta_a", t)
            self.w(e.args[1])
            self.o("sta_a", t + 2)
            self.o("sec")
            self.o("sbc_a", t)
            one, end = self.a.label(), self.a.label()
            self.a.br("bpl" if f == "min" else "bmi", one)            # the second is the larger: the first
            self.o("lda_a", t + 2)
            self.a.jmp(end)
            self.lab(one)
            self.o("lda_a", t)
            return self.lab(end)
        d, args = self.funcs[f], e.args
        names = [a.arg for a in d.args.args]
        assert len(names) == len(args), f
        busy = [any(isinstance(x, ast.Call) for x in ast.walk(a)) for a in args]
        held = []
        for i, (n, a) in enumerate(zip(names, args)):
            p = self.addr[f, n]
            if self.info[f][n] == "long":
                assert not any(busy[i + 1:])
                self.l(a)
                self.o("sta_a", p)
                self.o("stx_a", p + 2)
            else:
                self.w(a)
                if any(busy[i + 1:]):
                    self.o("pha")
                    held.append(p)
                else:
                    self.o("sta_a", p)
        for p in reversed(held):
            self.o("pla")
            self.o("sta_a", p)
        self.a.jsr(f)
        self.xk = None
        self.calls.setdefault(self.fn, set()).add(f)

    def cond(self, e, yes, no, following):
        """Go to yes or no; the one that follows is fallen into."""
        def go(op):                                  # op: the branch when true
            if following == yes:
                self.a.br(INV[op], no)
            else:
                self.a.br(op, yes)
                if following != no:
                    self.a.jmp(no)
        v = self.const(e)
        if v is not None:
            t = yes if v else no
            return None if t == following else self.a.jmp(t)
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return self.cond(e.operand, no, yes, following)
        if isinstance(e, ast.BoolOp):
            for x in e.values[:-1]:
                n = self.a.label()
                if isinstance(e.op, ast.And):
                    self.cond(x, n, no, n)
                else:
                    self.cond(x, yes, n, n)
                xk = self.xk
                self.a.at(n)
                self.xk = xk if not isinstance(x, (ast.BoolOp, ast.UnaryOp)) else None
            return self.cond(e.values[-1], yes, no, following)
        if not isinstance(e, ast.Compare):
            self.w(e)
            self.o("tay")
            return go("bne")
        assert len(e.ops) == 1, "one comparison at a time"
        l, r, op = e.left, e.comparators[0], type(e.ops[0])
        if "long" in (self.kind(l), self.kind(r)):
            if op in (ast.Eq, ast.NotEq):
                assert self.const(r) == 0
                t = self.temp()
                self.l(l)
                self.o("stx_a", t)
                self.o("ora_a", t)
                return go("beq" if op is ast.Eq else "bne")
            t = self.temp(4)
            self.l(l)
            self.o("sta_a", t)
            self.o("stx_a", t + 2)
            self.l(r)
            self.o("sta_a", t + 4)
            self.o("stx_a", t + 6)
            self.o("lda_a", t)
            self.o("clc" if op in (ast.Gt, ast.LtE) else "sec")
            self.o("sbc_a", t + 4)
            self.o("lda_a", t + 2)
            self.o("sbc_a", t + 6)
            return go("bmi" if op in (ast.Lt, ast.LtE) else "bpl")
        if self.direct(l) and not self.direct(r):
            l, r = r, l
            op = {ast.Lt: ast.Gt, ast.Gt: ast.Lt, ast.LtE: ast.GtE, ast.GtE: ast.LtE}.get(op, op)
        self.w(l)
        d = self.direct(r)
        if d == ("i", 0) and op in (ast.Eq, ast.NotEq, ast.Lt, ast.GtE):
            self.o("tay")
            return go({ast.Eq: "beq", ast.NotEq: "bne", ast.Lt: "bmi", ast.GtE: "bpl"}[op])
        if d and op in (ast.Eq, ast.NotEq):
            self.o("cmp_" + d[0], d[1])
            return go("beq" if op is ast.Eq else "bne")
        if d:
            self.o("clc" if op in (ast.Gt, ast.LtE) else "sec")
            self.o("sbc_" + d[0], d[1])
            return go("bmi" if op in (ast.Lt, ast.LtE) else "bpl")
        self.o("pha")
        self.w(r)
        if op in (ast.Eq, ast.NotEq):
            self.o("sec")
            self.o("sbc_s", 1)
            self.o("ply")
            self.o("tay")
            return go("beq" if op is ast.Eq else "bne")
        op = {ast.Lt: ast.Gt, ast.Gt: ast.Lt, ast.LtE: ast.GtE, ast.GtE: ast.LtE}[op]        # r against l
        self.o("clc" if op in (ast.Gt, ast.LtE) else "sec")
        self.o("sbc_s", 1)
        self.o("ply")
        self.o("tay")
        go("bmi" if op in (ast.Lt, ast.LtE) else "bpl")

    # ---- statements

    def store(self, name, kind="w"):
        p = self.place(name)
        self.o("sta_a", p)
        if kind == "long":
            self.o("stx_a", p + 2)
        if self.xk == p:
            self.xk = None

    def body(self, ss, brk=None, cont=None):
        for x in ss:
            self.stmt(x, brk, cont)

    def stmt(self, x, brk, cont):
        if isinstance(x, (ast.Global, ast.Pass)) or isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant):
            return
        if isinstance(x, ast.Expr):
            if x.value.func.id != "event":
                self.call(x.value)
            return
        if isinstance(x, (ast.Assign, ast.AnnAssign)):
            n = (x.targets[0] if isinstance(x, ast.Assign) else x.target).id
            k = self.loc.get(n, "w")
            if k == "w" and self.const(x.value) == 0:
                self.o("stz_a", self.place(n))
                self.xk = None if self.xk == self.place(n) else self.xk
                return
            (self.l if k == "long" else self.w)(x.value)
            return self.store(n, k)
        if isinstance(x, ast.AugAssign):
            if isinstance(x.op, (ast.Add, ast.Sub)) and self.const(x.value) == 1:
                self.o("inc_a" if isinstance(x.op, ast.Add) else "dec_a", self.place(x.target.id))
                self.xk = None if self.xk == self.place(x.target.id) else self.xk
                return
            self.w(ast.BinOp(ast.Name(x.target.id, ast.Load()), x.op, x.value))
            return self.store(x.target.id)
        if isinstance(x, ast.Return):
            if x.value is not None:
                self.w(x.value)
            return self.o("rts")
        if isinstance(x, ast.If):
            yes, no, end = self.a.label(), self.a.label(), self.a.label()
            self.cond(x.test, yes, no, yes)
            self.lab(yes)
            self.body(x.body, brk, cont)
            if x.orelse:
                if not isinstance(x.body[-1], (ast.Return, ast.Break, ast.Continue)):
                    self.a.jmp(end)
                self.lab(no)
                self.body(x.orelse, brk, cont)
                return self.lab(end)
            return self.lab(no)
        if isinstance(x, ast.For):
            n, (lo, hi) = x.target.id, x.iter.args
            top, nxt, end = self.a.label(), self.a.label(), self.a.label()
            d = self.direct(hi)
            if not d or d[0] == "x":
                self.w(hi)
                d = "a", self.temp()
                self.o("sta_a", d[1])
            self.w(lo)
            self.store(n)
            self.lab(top)
            self.body(x.body, end, nxt)
            self.lab(nxt)
            self.o("inc_a", self.place(n))
            self.o("lda_a", self.place(n))
            self.o("cmp_" + d[0], d[1])
            self.a.br("bne", top)
            return self.lab(end)
        if isinstance(x, ast.Break):
            return self.a.jmp(brk)
        if isinstance(x, ast.Continue):
            return self.a.jmp(cont)
        raise SyntaxError(f"{self.fn}: {ast.unparse(x)}")

    def udiv(self):
        """a (32 bits) // b, both positive, the answer 16 bits: the arithmetic unit when a fits 15 bits, else by hand."""
        a, b, o = self.addr["udiv", "a"], self.addr["udiv", "b"], self.o
        slow, loop, no, big = (self.a.label() for _ in range(4))
        o("lda_a", a + 2)
        self.a.br("bne", slow)
        o("lda_a", a)
        self.a.br("bmi", slow)
        self.divide(b)
        o("lda_l", 0x2306)
        self.unit(0)
        o("rts")
        self.a.at(slow)                              # the high word is the remainder, the low one shifts into the answer
        o("ldy_i", 16)
        o("lda_a", a + 2)
        self.a.at(loop)
        o("asl_a", a)
        o("rol")
        self.a.br("bcs", big)
        o("cmp_a", b)
        self.a.br("bcc", no)
        self.a.at(big)
        o("sbc_a", b)
        o("inc_a", a)
        self.a.at(no)
        o("dey")
        self.a.br("bne", loop)
        o("lda_a", a)
        o("rts")

    def umod(self):
        self.o("lda_a", self.addr["umod", "a"])
        self.divide(self.addr["umod", "n"])
        self.o("lda_l", 0x2308)
        self.unit(0)
        self.o("rts")

    def far(self, at):                               # find.asm's own bank, its entrances at its start
        self.a.raw(0x22, *(self.find + at).to_bytes(3, "little"))
        self.o("rts")

    def nn_find(self):
        self.o("ldy_a", self.addr["nn_find", "n"])
        self.o("lda_a", self.addr["nn_find", "on"])
        self.far(0)

    def nn_begin(self):
        self.far(3)

    def nn_next(self):
        self.far(6)

    find = 0xBC8000

    def divide(self, b):
        self.o("tax")
        self.unit(1)
        self.o("txa")
        self.o("sta_l", 0x2251)
        self.o("lda_a", b)
        self.o("sta_l", 0x2253)
        self.o("nop")
        self.o("nop")

    def unit(self, mode):
        """The arithmetic unit's mode (0 multiply, 1 divide), A kept in Y."""
        self.o("tay")
        self.a.raw(OPS["sep"], 0x20, 0xA9, mode, OPS["sta_l"], 0x50, 0x22, 0x00, OPS["rep"], 0x20)
        self.o("tya")

    def generate(self):
        self.a, self.temps, self.calls, self.fix = Asm(), {}, {}, []
        for f, d in self.funcs.items():
            if f == "event":
                continue
            self.enter(d)
            self.xk = None
            self.a.at(f)
            if f in HAND:
                getattr(self, f)()
                continue
            if f == "step":
                self.unit(0)                         # the game may have left it at dividing
            self.body(d.body)
            if not isinstance(d.body[-1], ast.Return):
                self.o("rts")
        for name, v in self.tables.items():
            self.a.at("T" + name)
            self.a.raw(*b"".join((x & 0xFFFF).to_bytes(2, "little") for x in v))

    def build(self, ram, game, bank=0xB9, org=0x8000, limit=None):
        """ram: where its own memory begins (absolute, the data bank's); game: {name: address} of the game's arrays and variables."""
        self.addr, self.addr_t, at = {}, {}, ram
        for n, k in self.vars.items():
            if n in game:
                self.addr[n] = game[n]
            elif k == "in":
                self.addr[n], at = at, at + 2
        self.state0 = at
        for n, k in self.vars.items():
            if k == "state" and n not in game:
                self.addr[n], at = at, at + 2
        self.state1 = at
        for n, k in self.vars.items():
            if n not in self.addr:
                self.addr[n], at = at, at + 2
        for n, (size, k) in self.arrays.items():
            if n in game:
                self.addr[n] = game[n]
            else:
                self.addr[n], at = at, at + 2 * size
        base = at
        for f, kinds in self.info.items():           # a first pass: how many temporaries, who calls whom
            for n in kinds:
                self.addr[f, n] = 0
        self.generate()
        need = {f: sum(4 if k == "long" else 2 for k in kinds.values()) + 2 * self.temps.get(f, 0) for f, kinds in self.info.items()}
        depth = {}

        def place(f, p, path=()):
            assert f not in path, f"recursion: {path} {f}"
            if p > depth.get(f, -1):
                depth[f] = p
                for g in self.calls.get(f, ()):
                    place(g, p + need[f], path + (f,))
        roots = set(self.info) - {g for c in self.calls.values() for g in c}
        for f in roots:
            place(f, base)
        self.end = max(depth[f] + need[f] for f in depth)
        for f, kinds in self.info.items():
            p = depth[f]
            for n, k in kinds.items():
                self.addr[f, n], p = p, p + (4 if k == "long" else 2)
            self.addr_t[f] = p
        assert limit is None or self.end <= limit, f"memory to ${self.end:X}, over ${limit:X}"
        self.generate()
        _, at, _ = self.a.link(org)
        for i, name in self.fix:                     # the tables: long addresses
            self.a.items[i] = ("b", bytes([OPS["lda_lx"]]) + (bank << 16 | org + at["T" + name]).to_bytes(3, "little"))
        code, at, rel = self.a.link(org)
        self.sym = {k: org + v for k, v in at.items() if not k.startswith(".")}
        return code, self.sym, rel
