"""A pad that goes for the body: the ROM bot's play but for its defence, which skates to where the carrier will be and checks whenever it is near."""


def make(b):
    was = b.defence

    def hunt():
        o = b.owner
        if o < b.th0 or o >= b.th0 + 6 or b.POS[o] == 0 or b.POS[b.me] == 0:
            return was()
        d = b.dist(o, b.mx, b.my)
        n = min([999] + [b.dist(k, b.X[o], b.Y[o]) for k in range(b.my0, b.my0 + 6) if k != b.me and b.POS[k] > 0])
        T = min(24, d * 256 // (b.hyp(b.mvx, b.mvy) + 200))
        ny = -262 if b.s > 0 else 262
        tx, ty = b.X[o] + (T * b.VX[o] >> 8), b.Y[o] + (T * b.VY[o] >> 8)
        ty += 6 if ny > b.Y[o] else -6                       # a little to the goal's side of him
        a = b.go(tx - b.mx, ty - b.my)
        if n + 40 < d and b.every(20):
            a |= b.B
        elif d < 55 and b.every(12) and (b.X[o] - b.mx) * (b.mvx - b.VX[o]) + (b.Y[o] - b.my) * (b.mvy - b.VY[o]) > 100 * d:
            a |= b.C
        return a
    b.defence = hunt
    return b
