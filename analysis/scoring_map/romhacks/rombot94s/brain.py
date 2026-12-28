"""The SNES ROM bot's brain, once: this file runs as Python (the twin in the harness) and compiled to the SA-1's 65816 (py65816.py makes the
ROM's code from the same lines). So a rule is changed here only. What is allowed: whole numbers of 16 bits, products of two of them (32 bits,
used at once: compared, shifted down or divided), names declared below, no recursion. "seen": as if attacking up the screen. Skaters are 0-11,
the puck's index is 14. Speeds are 1/256 of a rink unit a frame, chances 1/256. rom_bot_brain.py says more about each rule; the SNES's own
are in snes_rom_bot_brain.py."""
from py65816 import s16, table, var, words                  # s16: to a signed 16-bit number (nothing to do in the ROM)

# ---- the reader's block: X, Y ... are the game's own arrays in the ROM
X, Y, POS, FLAGS, ATTR, FACE, SHP = words(16, "game"), words(16, "game"), words(16, "game"), words(16, "game"), words(16, "game"), words(16, "game"), words(16, "game")
VX, VY = words(16), words(16)
PZ, ots, ps, ticks = var("in"), var("in"), var("in"), var("in")
owner = var("in")                                           # the carrier 0-11, or -1
my0 = var("in")                                             # the first of its own skaters: 0 or 6
level = var("in")

# ---- its state, cleared when it joins
(seed, frame, phase, t, c_left, mate, passer, relief, lastx, lasty, stuck, hold, draws, shoot_ok, drawn, plan, cross_slap, cross_side,
 plan_f, cross_aim, open_shot, slap_aim, slap75, cycle, brk, deked, stops, gk_on, gk_take, poke_seen, poked, back_c, switch_b, faceoff_f,
 gk_n, gk_wait, gk_b, b_down, poke_pick, waited, aim_n, aim_d, ot_n, ot_d, ot_was, ot_hit, a_was,
 nn_at, nn_pad, nn_hand, nn_seq, played) = (var("state") for _ in range(52))
# ---- worked out anew at each decision
th0, me, gi, s, mx, my, mvx, mvy, ax, ay, vxa, vya, out, near, ahead, shot_now, px, py, pvx, pvy = (var("now") for _ in range(20))
nn_q0, nn_q1, nn_q2, nn_q3, nn_q4, nn_q5, nn_n, nn_c, nn_b = (var("now") for _ in range(9))

UP, DOWN, LEFT, RIGHT, B, C, XB = 1, 2, 4, 8, 16, 32, 128
DPAD, NOPAD, NOC, NOB = 15, -16, -33, -17
PADS = table(1, 9, 8, 10, 2, 6, 4, 5)
GK_TRY = table(256, 256, 64, 128, 192)
HOLD = table(0, 1, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 17, 18, 20, 22, 24, 26, 28, 31, 33, 37, 41, 45, 51, 59, 71, 96)
FX, FY = table(0, 1, 1, 1, 0, -1, -1, -1), table(1, 1, 0, -1, -1, -1, 0, 1)
FREE, CARRY, PASS, SHOT, WRIST, SLAP, DRIVE, SWING, DUMP, GOALIE, FOLLOW, PRESS = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11
NET, P = 264, 14
DEKEHOLD = 1
MIX = 96        # of 256: against a goalie a person has played (seen on a pad with the puck on this side), his own deke left out this often more on a clean run
# people's goals followed frame by frame (snes_rom_bot_plays.py, 2026-12-25): the room to begin and to go on; its own deke on clean free runs
NN, NNROOM, NNKEEP, NNDEKE, LISTS = 1, 15, 11, 1, 6
# the SNES's own deke (snes_rom_bot_break.py, 2026-12-24): up the lane at LANE, across and up from DRIFT up the ice, back across and up from SNAP, a tap
LANE, DRIFT, SNAP, DEKE_A, DEKE_LEN = -20, 140, 193, 14, 2
KEEP, KEEP_UP, GATE_L, GATE_R, GATE_V = 14, 22, -110, 40, 100          # once on the run: the room round him and ahead; where the drift may start


def reset():
    """The state as it joins (all else 0; seed and frame are the caller's)."""
    global cross_aim, slap75
    cross_aim = -1
    slap75 = -1


# ---- small things

def hyp(a, b):
    if a < 0:
        a = -a
    if b < 0:
        b = -b
    if a > b:
        return a + (b + (b << 1) >> 3)
    return b + (a + (a << 1) >> 3)


def dir8(dx, dy):
    a = abs(dx)
    b = abs(dy)
    if a > b:
        if b * 128 > a * 53:
            return (1 if dy > 0 else 3) if dx > 0 else (7 if dy > 0 else 5)
        return 2 if dx > 0 else 6
    if a * 128 > b * 53:
        return (1 if dy > 0 else 3) if dx > 0 else (7 if dy > 0 else 5)
    return 4 if dy < 0 else 0


def div(a: "long", b):
    """divs: toward zero."""
    neg = 0
    if a < 0:
        a = -a
        neg = 1
    if b < 0:
        b = -b
        neg ^= 1
    q = udiv(a, b)
    return -q if neg else q


def udiv(a: "long", b):                                     # by hand in the ROM (py65816.py)
    return a // b


def rnd():
    global seed
    seed = s16(seed * 25173 + 13849)
    return seed >> 8 & 255


def since(f):
    d = s16(frame - f)
    return 32767 if d < 0 else d


def every(n):
    """Once every n decisions."""
    return umod(frame & 32767, n) == 0


def umod(a, n):                                             # by hand in the ROM
    return a % n


def go(dx, dy):
    return PADS[dir8(dx, dy)]


def view(d):
    return PADS[d if s > 0 else d ^ 4]


def side(d):
    return view(-d & 7 if brk < 0 else d)


def shot(kind):
    """kind: 0 a one-timer, 1 a wrist shot or a dump-in (its d-pad is held on), 2 a deke, 3 a slapshot."""
    global phase, t, shot_now
    phase = SHOT
    t = 0
    shot_now = kind == 1 or DEKEHOLD and kind == 2
    event(kind)


def event(kind):                                            # the harness's; nothing in the ROM
    pass


def start(ph):
    global phase, t
    phase = ph
    t = 0


def is_open(by):
    """Is their goalie more than by off the line from the carrier to the net?"""
    ny = s * NET - my
    c: "long" = (X[gi] - mx) * ny + (Y[gi] - my) * mx
    return abs(c) >= by * hyp(mx, ny)


def on_path(o, dx, dy, L, wide):
    """Skater o within wide of the line from the carrier along (dx, dy), between its ends."""
    ox = X[o] - mx
    oy = Y[o] - my
    d: "long" = ox * dx + oy * dy
    if d <= 0 or d >= L * L:
        return 0
    return abs(ox * dy - oy * dx) < wide * L


def dist(k, x, y):
    return hyp(X[k] - x, Y[k] - y)


# ---- the decision

def lone():
    """None of his own on the ice with him: a shootout, before the shot too."""
    for k in range(my0, my0 + 6):
        if k != me and POS[k] >= 0:
            return 0
    return 1


def step():
    global frame, th0, me, c_left, a_was, aim_n, aim_d, shot_now, t
    if phase == SWING or phase == WRIST or phase == SLAP:
        t += ticks - 1
    c_was = c_left
    shot_now = 0
    frame = s16(frame + 1)
    th0 = 6 - my0
    me = -1
    for k in range(my0, my0 + 6):
        if FLAGS[k] & 8 and not (ps and POS[k] < 0):
            me = k
            break
    if me < 0:
        return 0
    copies()
    if FLAGS[me] & 1024:
        return fight()
    if phase == PRESS:                                      # a goal's shot is played to its end, the puck gone or not
        o = press()
        a_was = o & C
        return o
    o = decide()
    if o & B and owner != me and lone():                    # a penalty shot's shooter waiting for the puck: a late B would pass it away
        o &= NOB
    if phase == PRESS:
        a_was = o & C
        return o
    o = one_timer(o, c_left == 3 and c_was != 3)
    if phase != SWING and not (deked and shot_now):         # the deke's presses as they are
        o = keep_off(o)
        if o & C and not a_was and owner == me and POS[me] and backhand():
            o &= NOC
    a_was = o & C
    if shot_now:
        aim_n = 14 if deked else 8
        aim_d = o & DPAD
    elif aim_n:
        aim_n -= 1
        o = o & NOPAD | aim_d
    return o


def fight():
    """To the other fighter, and high punches: a press every 4 decisions, on the easier levels every 16."""
    o = 0
    for k in range(th0, th0 + 6):
        if FLAGS[k] & 1024:
            d = X[k] - mx
            if abs(d) > 22:
                o = RIGHT if d > 0 else LEFT
            break
    if frame & (2 if level == 0 or level == 4 else 8):
        o |= C
    return o


def copies():
    global mx, my, mvx, mvy, px, py, pvx, pvy
    mx = X[me]
    my = Y[me]
    mvx = VX[me]
    mvy = VY[me]
    px = X[P]
    py = Y[P]
    pvx = VX[P]
    pvy = VY[P]


def decide():
    global gi, s, t, phase, c_left
    if ps:
        if POS[me] == 0 and owner != me:
            return net_front(NET if my > 0 else -NET, 0)
    else:
        a = goalie()
        if a >= 0:
            return a
    gi = th0 + 5
    for k in range(th0, th0 + 6):
        if POS[k] == 0:
            gi = k
            break
    s = 1 if Y[gi] > 0 else -1
    if owner == me and POS[me] == 0:
        t = t + 1 if phase == GOALIE else 0
        phase = GOALIE
        return goalie_pass()
    if phase == GOALIE:
        start(FREE)
    if phase == SHOT and c_left > 0:
        c_left -= 1
        t += 1
        return C | view(0)
    if owner == me:
        if phase == SHOT and t < 15:
            t += 1
            return 0
        return offence()
    if phase == PASS and t < 70 and owner < 0:
        return pass_flies()
    if phase != FREE and phase != SHOT:
        start(FREE)
    elif phase == SHOT and t > 90:
        phase = FREE
    t += 1
    return defence()


def pass_flies():
    global t, c_left
    t += 1
    r = me if me != passer else mate
    if relief:
        return go(px + (pvx >> 6) - X[r], py + (pvy >> 6) - Y[r])
    dx = X[r] - px
    dy = Y[r] - py
    d = hyp(dx, dy)
    close = div((pvx - VX[r]) * dx + (pvy - VY[r]) * dy, d if d else 1)
    if d < 24 or close > 77 and d * 256 < 23 * close:
        shot(0)
        c_left = 3
    return view(0)


# ---- the pad's last word

def one_timer(o, pressed):
    global ot_n, ot_d, ot_was, ot_hit
    if pressed:
        ot_n = 0
        if abs(pvx) > 77:
            ot_n = 41
            ot_d = RIGHT if pvx > 0 else LEFT
            ot_was = ots
            ot_hit = 0
    if ot_n == 0:
        return o
    ot_n -= 1
    if ots != ot_was and not ot_hit:
        ot_hit = 1
        ot_n = 1
    elif owner >= 0:
        ot_n = 0
        return o
    return o & NOPAD | ot_d


def backhand():
    """The net 34+ degrees to the side his stick isn't on, from over 40 out."""
    ny = s * NET - my
    if abs(ny) <= 40:
        return 0
    f = FACE[me] & 7
    fx = FX[f]
    fy = FY[f]
    fwd = ny * fy - mx * fx
    off = -mx * fy - ny * fx
    if left(me):
        off = -off
    return off > 0 and (fwd <= 0 or off * 256 > fwd * 173)


def left(k):
    return ATTR[k] & 2048 == 0


def keep_off(o):
    """Their goalie in his crease: round him; off him once he has it covered."""
    g = -1
    for k in range(th0, th0 + 6):
        if POS[k] == 0:
            g = k
            break
    if g < 0 or POS[me] == 0:
        return o
    qx = X[g]
    qy = Y[g]
    a = abs(qy)
    if abs(qx) > 40 or a < 228 or a > 259:
        return o
    dx = qx - mx
    dy = qy - my
    d = hyp(dx, dy)
    if d < 60 and owner != me and (owner == g or owner < 0 and hyp(px - qx, py - qy) < 30):
        return go(-dx, -dy)
    if d >= 40:
        return o
    vx = 0
    vy = 0
    if o & RIGHT:
        vx = 1
    if o & LEFT:
        vx -= 1
    if o & UP:
        vy = 1
    if o & DOWN:
        vy -= 1
    if vx == 0 and vy == 0:
        vx = mvx
        vy = mvy
    if vx * dx + vy * dy <= 0:
        return o
    ex = 77 * dx >> 8
    ey = 77 * dy >> 8
    if dx * vy - dy * vx >= 0:
        return o & NOPAD | go(-dy - ex, dx - ey)
    return o & NOPAD | go(dy - ex, -dx - ey)


# ---- the goalie taken against a carrier coming in

def goalie():
    global gk_on, gk_b, gk_n, gk_take, gk_wait
    gk = -1
    for k in range(my0, my0 + 6):
        if POS[k] == 0:
            gk = k
            break
    if gk < 0:
        return -1
    ny = NET if Y[gk] > 0 else -NET
    threat = 0
    if owner >= th0 and owner < th0 + 6:
        o = abs(ny - Y[owner])
        wide = abs(X[owner])
        v = VY[owner] if ny > 0 else -VY[owner]
        threat = o <= 120 and wide <= 70 and v > 51 or o <= 80 and wide <= 100 or me == gk and o <= 140 and since(gk_on) == 1
    elif owner < 0 and me == gk:
        threat = hyp(px, py - ny) < 160
    if me == gk:
        if owner == me:
            return -1
        if threat:
            gk_on = frame
            return net_front(ny, 1)
        gk_b ^= 1
        return B if gk_b else 0
    if threat and not gk_wait:
        gk_n = gk_n + 1 if since(gk_take) == 1 else 1
        gk_take = frame
        if gk_n == 1 and level and rnd() >= GK_TRY[level]:
            gk_wait = 120
            return -1
        if gk_n > 40:
            gk_wait = 3600
            return -1
        return XB
    if gk_wait:
        gk_wait -= 1
    return -1


def net_front(ny, post):
    """The goalie between the puck and the net's middle, 14 out."""
    dy = py - ny
    L = hyp(px, dy)
    if L == 0:
        L = 1
    d = min(14, L >> 1)
    tx = div(d * px, L)
    ty = ny + div(d * dy, L)
    if post and (-dy if ny > 0 else dy) < 8:
        tx = max(-11, min(11, px))
        ty = ny - 4 if ny > 0 else ny + 4
    tx -= mx
    ty -= my
    return 0 if hyp(tx, ty) <= 2 else go(tx, ty)


def goalie_pass():
    global waited
    if t == 0:
        waited = 0
    n = 999
    for o in range(th0, th0 + 6):
        if POS[o] > 0:
            n = min(n, dist(o, mx, my))
    if t < 45 and n >= 35:
        waited = t + 1
        return 0
    if t < waited or (t - waited) & 15 >= 3:
        return 0
    best = -1
    far = -999
    roomy = -1
    most = -1
    for k in range(my0, my0 + 6):
        if k == me or POS[k] <= 0:
            continue
        dx = X[k] - mx
        dy = Y[k] - my
        L = hyp(dx, dy)
        clear = 1
        room = 999
        for o in range(th0, th0 + 6):
            if POS[o] <= 0:
                continue
            r = dist(o, X[k], Y[k])
            room = min(room, r)
            if r < 34 or dist(o, mx, my) < 22 or on_path(o, dx, dy, L, 34):
                clear = 0
        u = Y[k] if my < 0 else -Y[k]
        if clear and u > far:
            best = k
            far = u
        if room > most:
            roomy = k
            most = room
    if best < 0:
        if t < 240:                                         # every lane covered: it holds on to it
            return 0
        best = roomy
        if best < 0:
            return 0
    return B | go(X[best] - mx, Y[best] - my)


# ---- with the puck

def pass_to(k, rel):
    global mate, relief, passer
    mate = k
    relief = rel
    passer = me
    start(PASS)
    return B | go(X[k] - mx, Y[k] - my)


# 2026-12-27, the user: easy to check, soft shots from the side, few one-timers
WIDE, PRESSURE = 45, 180


def pressed():
    """A checker is 4 to 16 frames away: the puck to a mate who is free, most times."""
    best = 0
    for o in range(th0, th0 + 6):
        if o == gi or POS[o] <= 0:
            continue
        rx = X[o] - mx
        ry = Y[o] - my
        d = hyp(rx, ry)
        if d >= 70 or d == 0:
            continue
        c: "long" = rx * (mvx - VX[o]) + ry * (mvy - VY[o])
        if c <= 307 * d:                                    # closing at 1.2 a frame or more
            continue
        w = div(c, d)
        d = max(0, d - 18) << 8
        if d >= 4 * w and d < 17 * w:
            best = 1
    if not best or rnd() >= PRESSURE:
        return -1
    k = open_mate() if ay > 89 else -1
    if k < 0:
        k = relief_mate()
    if k < 0:
        return -1
    return pass_to(k, 0 if ay > 89 else 1)


def offence():
    global ax, ay, vxa, vya, out, open_shot, slap75, lastx, lasty, stuck, brk, near, ahead, t, phase, deked, played
    if s > 0:
        ax = mx
        ay = my
        vxa = mvx
        vya = mvy
    else:
        ax = -mx
        ay = -my
        vxa = -mvx
        vya = -mvy
    out = NET - ay
    near = 9999
    nk = gi
    for o in range(th0, th0 + 6):
        if o != gi and POS[o] >= 0:
            d = dist(o, mx, my)
            if d < near:
                near = d
                nk = o
    ahead = s * (Y[nk] - my) > -5
    if FLAGS[gi] & 8 and not ps:
        played = 1
    if not ps and out > 60 and (phase == CARRY or phase == FREE or phase == FOLLOW or phase == DRIVE):
        a = pressed()
        if a >= 0:
            return a
    if NN and not ps:
        a = follow()
        if a >= 0:
            return a
    if (phase == CARRY or phase == FREE or phase == DRIVE) and not ps and out > 4 and out <= 150 and abs(ax) <= 15 + (230 * out >> 8):
        if hyp(X[gi], Y[gi] - s * NET) >= 35 and is_open(25):
            start(WRIST)
            open_shot = 1
    if phase != WRIST:
        open_shot = 0
    if ay < 89:
        slap75 = -1
    if phase == FREE or phase == SHOT:
        start(CARRY)
        lastx = mx
        lasty = my
        stuck = 0
        brk = 0
    t += 1
    if phase == CARRY:
        if not alone():
            brk = 0
        elif not brk:
            brk = -1 if ax > 0 else 1
            if deked:
                deke_over(0)
            if rnd() < 51 * (1 + stops):
                brk = 3
            if played and not ps and rnd() < MIX:
                brk = 3
        a = carry()
        if a >= 0:
            return a
    if phase == DRIVE:
        if near < 14:
            start(CARRY)
            brk = 3
            return view(0)
        if ay < SNAP:
            return side(1)
        start(SWING)
    if phase == SWING:
        if t < DEKE_A:
            return side(7)
        if t == DEKE_A and abs(ax) >= WIDE and not ps:      # too far to the side for it
            start(CARRY)
            brk = 3
            return view(2 if ax < 0 else 6)
        if t < DEKE_A + DEKE_LEN:
            return C | side(7)
        deked = 1
        shot(2)
        return side(6)
    if phase == PASS:
        if me == mate or t > 4 + LATE[level]:
            start(CARRY)
            return view(0)
        return (B if t < 3 else 0) | go(X[mate] - mx, Y[mate] - my)
    if phase == WRIST:
        return wrist()
    if phase == DUMP:
        d = view(1 if ax < 0 else 7)
        if t < 4:
            return C | d
        shot(1)
        return d
    if phase == SLAP:
        if t < 36:
            return C | PADS[slap_aim]
        shot(3)
        return PADS[slap_aim]
    return 0


LATE = table(0, 0, 8, 4, 2)


def deke_over(goal):
    global deked, stops
    deked = 0
    stops = 0 if goal else min(3, stops + 1)


def across():
    return -vxa if brk < 0 else vxa


def alone():
    """In on goal, none of them near or in the way but the goalie."""
    run = brk == 1 or brk == -1
    if out < 60 or out > NET or abs(ax) >= 125 or vya <= (0 if run else 102):
        return 0
    room = KEEP if run else 45
    lead = KEEP_UP if run else 90
    for o in range(th0, th0 + 6):
        if POS[o] > 0:
            d = dist(o, mx, my)
            if d < room or d < lead and s * (Y[o] - my) > 0:
                return 0
    return 1


def free_run():
    """No passing: up the lane, then the deke, if he is near enough to it."""
    global brk
    x = -ax if brk < 0 else ax
    if ay >= DRIFT:
        if ay < SNAP and x > GATE_L and x < GATE_R and vya > GATE_V:
            start(DRIVE)
            return -1
        brk = 3
        return lane_in()
    want = (LANE - x) * 15
    v = across()
    return side(1 if v < want - 31 else 7 if v > want + 31 else 0)


def lane_in():
    """Up the lane at -55, that bends in to (-45, 140)."""
    x = -ax if brk < 0 else ax
    v = across()
    if ay < 40:
        return side(dir8(-55 - x, 80))
    k = min(256, (ay - 40) * 771 >> 8)
    want = (k >> 1) + ((k * 10 >> 8) - 55 - x) * 8
    return side(1 if v < want - 31 else 7 if v > want + 31 else 0)


def wrist():
    global cross_aim
    aim = 2 if X[gi] < 0 else 6                             # the side he leaves
    if cross_aim >= 0:
        aim = cross_aim
    if is_open(8):
        ny = s * NET - my
        c: "long" = (X[gi] - mx) * ny + (Y[gi] - my) * mx
        aim = 6 if (c > 0) == (ny > 0) and c != 0 else 2
    if open_shot:
        aim = 4
    if t < (12 if cross_aim >= 0 else 4):
        return C | PADS[aim]
    shot(1)
    cross_aim = -1
    return PADS[aim]


def carry():
    global stuck, lastx, lasty, brk, relief
    if umod(t, 30) == 0:
        stuck = stuck + 1 if dist(me, lastx, lasty) < 4 else 0
        lastx = mx
        lasty = my
    if stuck >= 2:
        if umod(t, 30) == 29:
            stuck = 0
        return view(2 if ax < 0 else 6)
    if brk == 1 or brk == -1:
        if ay < 175:
            return free_run()
        brk = 3
    if slot_slap():
        return -1
    if out >= 60 and out <= 100 and abs(ax) < 45:
        k = front_mate()
        if k >= 0:
            return pass_to(k, 0)
    a = cross_plan()
    if a >= 0:
        return a
    if ay > 170 and ay < NET and abs(ax) >= 140:
        return view(dir8(-ax, max(0, 215 - ay) + 5))
    a = habits()
    if a >= 0:
        return a
    relief = 0
    if ay > 170 and ay < NET - 10 and abs(ax) < 140 and shoot_ok and (is_open(5) or rnd() < 8):
        k = slot_shot(0)
        if k == PASS or k == SLAP:
            return -1
        if k == WRIST:
            start(WRIST)
            return -1
    if ay > 89:
        return zone()
    if ay < -250 and abs(ax) < 55:
        return view(dir8((-80 if ax <= 0 else 80) - ax, 10))
    return lane_in()


def hold_len():
    n = 74 if ay < -89 else 53 if ay > 89 else 94
    return max(8, n * HOLD[rnd() >> 3] >> 4)


def habits():
    """People's carrying: nothing for a while, then a pass, a slapshot, a dump-in or the leave to shoot."""
    global hold, shoot_ok, draws, slap_aim
    if ay > 89 and every(6) and rnd() < 26:
        k = open_mate()
        if k >= 0:
            return pass_to(k, 0)
    if t <= 1:
        hold = hold_len()
        shoot_ok = 0
        draws = 0
    if ay > 200 and abs(ax) < 40:
        shoot_ok = 1
    if t < hold:
        return -1
    hold = t + hold_len()
    if ay > 89:
        k = open_mate()
        if k >= 0:
            return pass_to(k, 0)
    k = relief_mate()
    if k >= 0 and rnd() < (205 if ay < -89 else 141 if ay > 89 else 179):
        return pass_to(k, 1)
    if ay > 90 and abs(ax) < 35 and out > 40 and out < (130 if SHP[me] >= 23 else 110):
        p = 23 if SHP[me] < 13 else 128
        if abs(mvx) < 128:
            p = p * 85 >> 8
        if not is_open(5):
            p = p * 77 >> 8
        p = min(230, p << 1) if forehand() else 0
        if rnd() < p:
            slap_aim = far_side()
            start(SLAP)
            return C | view(4)
    if ay > 30 and ay <= 89 and near < 40 and ahead and rnd() < 128:
        start(DUMP)
        return C | view(1 if ax < 0 else 7)
    if ay > 89 and not shoot_ok:
        draws += 1
        shoot_ok = rnd() < 102 or draws >= 2
    return -1


def cross_plan():
    """On some visits to the zone: across the slot from the wing, then the shot at the side he comes from."""
    global plan, drawn, plan_f, cross_side, cross_slap, slap_aim, cross_aim
    if ay < 89:
        plan = 0
        drawn = 0
        return -1
    if not drawn:
        drawn = 1
        plan_f = frame
        cross_side = 0
        cross_slap = 0
        plan = rnd() < (38 if SHP[me] >= 18 else 31)
        if plan and SHP[me] >= 18:
            cross_slap = rnd() < 154
    if not plan:
        return -1
    if since(plan_f) > 180:
        plan = 0
        return -1
    if not cross_side:
        if abs(ax) >= 35 and out >= 95 and out <= 175:
            cross_side = 1 if ax >= 0 else -1
        elif out < 95 or abs(ax) >= 35:
            plan = 0
            return -1
        else:
            return view(dir8((60 if ax >= 0 else -60) - ax, 30))
    if out < 30:
        plan = 0
        return -1
    x = ax if cross_side > 0 else -ax
    if cross_slap and x < 30 and out < 120 and forehand() and slot():
        start(SLAP)
        slap_aim = far_side()
        plan = 0
        cross_slap = 0
        return C | PADS[slap_aim]
    wx = (-384 if cross_side > 0 else 384) - vxa
    wy = 346 - vya
    a = 0 if hyp(wx, wy) < 31 else view(dir8(wx, wy))
    if x < 0 and out < 95 and (x < -8 or is_open(5)):
        start(WRIST)
        cross_aim = 1 if vxa > 0 else 7
        plan = 0
    return a


def nn_find(on, n):                                            # by hand in the ROM (find.asm): the recorded frame most like this one; 0 none near enough
    global nn_at, nn_pad
    at, _ = LIBRARY.find((nn_q0, nn_q1, nn_q2, nn_q3, nn_q4, nn_q5), nn_at if on else -1, n)
    if at < 0:
        return 0
    nn_at = at
    nn_pad = LIBRARY.pad[at]
    return 1


def nn_begin():                                             # by hand: where the goal's presses are, from the shot on
    global nn_seq
    nn_seq = LIBRARY.seq(nn_at)


def nn_next():                                              # by hand: the next of them
    global nn_seq
    nn_seq += 1
    return LIBRARY.press[nn_seq - 1]


def byte(v):
    return max(1, min(255, v + 128))


def turn(v):
    return v if nn_hand > 0 else -v


def way(w):
    """The pad held the way that person held it, his hand and end turned to ours."""
    if w & 8:
        return 0
    return view(w & 7 if nn_hand > 0 else -w & 7)


def follow():
    """People's goals followed frame by frame: the d-pad of the recorded moment most like this one, and at a goal's shot its presses to the end."""
    global phase, t, nn_hand, nn_q0, nn_q1, nn_q2, nn_q3, nn_q4, nn_q5
    on = phase == FOLLOW
    if on:
        t += 1
        if near < NNKEEP:
            start(CARRY)
            return -1
    else:
        if phase != CARRY and phase != FREE and phase != SHOT:
            return -1
        if out < 55 or out > 150 or near < NNROOM or vya < 77 or POS[gi] != 0:
            return -1
        if NNDEKE and brk != 3 and alone():
            return -1
    nn_hand = 1 if left(me) else -1
    nn_q0 = max(0, min(127, out * 205 >> 8))
    nn_q1 = byte(turn(ax) * 205 >> 8)
    nn_q2 = byte(turn(vxa) >> 4)
    nn_q3 = byte(vya >> 4)
    nn_q4 = byte(turn(s * X[gi]) << 1)
    nn_q5 = byte(turn(s * (px - mx)))
    if not nn_find(on, umod(frame & 32767, LISTS)):
        if on:
            start(CARRY)
        return -1
    if nn_pad & 128 and abs(ax) >= WIDE:
        if on:
            start(CARRY)
        return -1
    if nn_pad & 128:
        event(100)
        nn_begin()
        start(PRESS)
        return press()
    if not on:
        start(FOLLOW)
    return way(nn_pad)


def press():
    global phase, t
    w = nn_next()
    if w & 128:
        phase = SHOT
        t = 0
    return way(w) | (C if w & 64 else 0)


def slot():
    return abs(ax) < 35 and out >= 40 and out <= 130


def forehand():
    """Is the net on the stick's side of the way he faces?"""
    d = dir8(-mx, s * NET - my) - FACE[me]
    return (d & 7 if left(me) else -d & 7) < 4


def far_side():
    x = -mx if abs(mx) >= 8 else mvx if mvx else 1
    return 2 if x > 0 else 6


def slot_slap():
    """A strong shooter's slapshot, skating across the slot on his forehand; drawn once a visit to the zone."""
    global slap75, slap_aim
    if abs(mvx) < 128 or SHP[me] < 18 or out <= 40 or not slot() or not forehand():
        return 0
    if slap75 < 0:
        slap75 = rnd() < 115
    if slap75:
        start(SLAP)
        slap_aim = far_side()
    return slap75


def slot_shot(passed):
    """In the slot: a one-timer pass, a strong shooter's slapshot, a wrist shot, or 0."""
    if not passed:
        k = open_mate()
        if k >= 0:
            pass_to(k, 0)
            return PASS
    if slot_slap():
        return SLAP
    return WRIST if ay > 200 and abs(ax) < 40 and is_open(5) else 0


def zone():
    """Nothing else to do in their zone: to the slot when the way is clear, else round the top of it."""
    global cycle
    dy = s * NET - my
    L = hyp(mx, dy)
    clear = 1
    for o in range(th0, th0 + 6):
        if POS[o] > 0 and on_path(o, -mx, dy, L, 30):
            clear = 0
            break
    if clear:
        if out > 70:
            return view(dir8(-(ax * 102 >> 8), out - 62))
        k = open_mate()
        if k >= 0:
            return pass_to(k, 0)
        k = slot_shot(1)
        if k == SLAP:
            return C | PADS[slap_aim]
        if k == WRIST:
            start(WRIST)
            return 0
    if cycle == 0 or abs(ax - cycle * 55) < 20:
        cycle = -1 if ax >= 0 else 1
    return view(dir8(cycle * 55 - ax, out - 115))


# ---- whom to pass to

def crowded(k, room):
    for o in range(th0, th0 + 6):
        if o != gi and POS[o] >= 0 and dist(o, X[k], Y[k]) < room:
            return 1
    return 0


def blocked(dx, dy, L, wide):
    """One of them, their goalie too, on the pass's line."""
    for o in range(th0, th0 + 6):
        if POS[o] >= 0 and on_path(o, dx, dy, L, wide):
            return 1
    return 0


def open_mate():
    """For a one-timer across the slot, with the goalie on the carrier's side."""
    if X[gi] * mx <= 0:
        return -1
    for k in range(my0, my0 + 6):
        if k == me or POS[k] <= 0:
            continue
        o = NET - (Y[k] if s > 0 else -Y[k])
        dx = X[k] - mx
        a = abs(dx)
        if o <= 30 or o >= 120 or abs(X[k]) >= 60 or a <= 30 or a >= 130:
            continue
        dy = Y[k] - my
        L = hyp(dx, dy)
        if L >= 170 or crowded(k, 15):
            continue
        if not blocked(dx, dy, L, 5):
            return k
    return -1


def front_mate():
    """In front of the net, from the high slot."""
    for k in range(my0, my0 + 6):
        if k == me or POS[k] <= 0:
            continue
        o = NET - (Y[k] if s > 0 else -Y[k])
        if o > 4 and o < 75 and abs(X[k]) < 35 and o <= out - 15 and not crowded(k, 18) and lane(k):
            return k
    return -1


def relief_mate():
    best = -1
    by = 0
    for k in range(my0, my0 + 6):
        if k == me or POS[k] <= 0:
            continue
        dx = X[k] - mx
        dy = Y[k] - my
        L = hyp(dx, dy)
        u = Y[k] if s > 0 else -Y[k]
        if L >= 170 or s * dy < -30 or best >= 0 and u <= by or crowded(k, 40):
            continue
        if not blocked(dx, dy, L, 22):
            best = k
            by = u
    return best


def lane(k):
    """A pass to where k will be, past every defender where he will be when it goes by him."""
    T = 6 + (71 * dist(k, mx, my) >> 8)
    dx = X[k] + (T * VX[k] >> 8) - mx
    dy = Y[k] + (T * VY[k] >> 8) - my
    L = hyp(dx, dy)
    if L == 0:
        L = 1
    for o in range(th0, th0 + 6):
        if o == gi or POS[o] <= 0:
            continue
        ox = X[o] - mx
        oy = Y[o] - my
        for i in range(0, 2):
            a = div(ox * dx + oy * dy, L)
            f = 6 + (71 * max(0, min(L, a)) >> 8)
            ox = X[o] + (f * VX[o] >> 8) - mx
            oy = Y[o] + (f * VY[o] >> 8) - my
        a = div(ox * dx + oy * dy, L)
        if a > 0 and a < L and abs(ox * dy - oy * dx) < (30 if a < 70 else 22) * L:
            return 0
    return 1


# ---- without it

def defence():
    global faceoff_f, b_down, poke_seen, poke_pick, poked
    if owner < 0:
        d = hyp(px - mx, py - my)
        if PZ < 0:                                          # in the referee's hand
            faceoff_f = frame
            if deked:
                deke_over(abs(px) < 20 and abs(py) < 20)
            if d >= 40:
                return 0
        if PZ < 0 or abs(pvx) + abs(pvy) < 13 and d < 30 and since(faceoff_f) < 60:
            b_down ^= 1
            return (B if b_down else 0) | view(4)
        return loose()
    if owner < th0 or owner >= th0 + 6:
        return view(0)
    cx = X[owner]
    cy = Y[owner]
    cvx = VX[owner]
    cvy = VY[owner]
    ny = -268 if s > 0 else 268
    dy = ny - cy
    L = hyp(cx, dy)
    if L == 0:
        L = 1
    tx = cx + div(-14 * cx, L) + (6 * cvx >> 8) - mx
    ty = cy + div(14 * dy, L) + (6 * cvy >> 8) - my
    cx -= mx
    cy -= my
    dc = hyp(cx, cy)
    if (-cy if s > 0 else cy) > 10 and dc > 60:
        return behind(tx, ty)
    n = 999
    for k in range(my0, my0 + 6):
        if k != me and POS[k] > 0:
            n = min(n, dist(k, X[owner], Y[owner]))
    if POS[me] == 0:
        dc = 999
    if min(n, dc) + 25 < dc:
        a = off_puck(ny)
        if a >= 0:
            return a
    if dc < 120:
        a = boards(owner, dc)
        if a >= 0:
            return a
    rate: "long" = cx * (mvx - cvx) + cy * (mvy - cvy)
    o = 0
    if dc < 28:
        if since(poke_seen) > 30:
            poke_pick = rnd() < 154
        poke_seen = frame
        sp = hyp(cvx, cvy)
        if poke_pick and sp > 51 and sp < 410 and since(poked) > 60:
            if -(cvx * cx) - cvy * cy > 66 * (sp * dc >> 8):
                poked = frame
                return B | go(cx, cy)
    if dc < (70 if abs(X[owner]) > 95 or abs(Y[owner]) > 250 else 60) and every(10) and rate > 205 * dc:
        o = C
    if n + 50 < dc and every(20):
        o |= B
    return o | go(tx, ty)


def behind(tx, ty):
    """The carrier is past him: a mate on the right side of the puck, or a burst back."""
    global switch_b, back_c
    sx = px + (pvx >> 4)
    sy = py + (pvy >> 4)
    d = dist(me, sx, sy)
    if since(switch_b) >= 20:
        for k in range(my0, my0 + 6):
            if k != me and POS[k] > 0 and s * (Y[k] - Y[owner]) <= 0 and dist(k, sx, sy) + 10 < d:
                switch_b = frame
                return B
    sp = hyp(mvx, mvy)
    if sp > 128 and since(back_c) >= 60 and mvx * tx + mvy * ty > 181 * (sp * hyp(tx, ty) >> 8):
        back_c = frame
        return C | go(tx, ty)
    return go(tx, ty)


def off_puck(ny):
    """A mate has the carrier: the nearest other opponent."""
    best = -1
    d = 90
    for o in range(th0, th0 + 6):
        if o != owner and POS[o] > 0 and abs(ny - Y[o]) <= 300:
            r = dist(o, mx, my)
            if r < d:
                best = o
                d = r
    if best < 0:
        return -1
    r = boards(best, d)
    if r >= 0:
        return r
    hit = 0
    if d < 55 and every(15):
        if (X[best] - mx) * (mvx - VX[best]) + (Y[best] - my) * (mvy - VY[best]) > 128 * d:
            hit = C
    return hit | go(X[best] + (6 * VX[best] >> 8) - mx, Y[best] + (6 * VY[best] >> 8) - my)


def boards(k, d):
    """An opponent along the boards: from the inside, into them."""
    x = X[k]
    if abs(x) < 95 or abs(Y[k]) > 260:
        return -1
    tx = x + (6 * VX[k] >> 8) - mx
    ty = Y[k] + (6 * VY[k] >> 8) - my
    if (x - mx if x > 0 else mx - x) >= 6:
        return (C if d < 50 and every(10) else 0) | go(tx, ty)
    return go(tx - 30 if x > 0 else tx + 30, ty)


def loose():
    tx = px + (pvx >> 5)
    ty = py + (pvy >> 5)
    mine = 999 if POS[me] == 0 else dist(me, tx, ty)
    n = 999
    for k in range(my0, my0 + 6):
        if k != me and POS[k] > 0:
            n = min(n, dist(k, tx, ty))
    ny = s * 262
    d = hyp(tx, ty - ny)
    if d < 32 and dist(gi, px, py) < 22:
        if d == 0:
            d = 1
        tx = div(tx * 32, d)
        ty = ny + div((ty - ny) * 32, d)
    o = B if n + 50 < mine and every(20) else 0
    return o | go(tx - mx, ty - my)
