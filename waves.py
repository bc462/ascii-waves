#!/usr/bin/env python3
"""ASCII waves: an animated top-down ocean washing onto a beach, in the terminal.

Inspired by a reel by leo.code.art. Standard library only.

    python3 waves.py              # run until q / Ctrl-C
    python3 waves.py --fps 30 --seconds 16
    python3 waves.py --frames 3 --size 100x30 > out.ans   # headless render
"""

import argparse
import math
import os
import select
import shutil
import signal
import sys
import time

SECONDS = 60.0                 # length of one seamless loop
SWELL = (8, 0.075)             # (waves per loop, mean run-up up the beach)
FOAM = " .:~+ox0O8@"           # foam density ramp, thin -> thick
SAND = ".,:;:+x"               # sand texture ramp
BG = (5, 9, 11)                # background colour

LOW = 0.565                    # low-water mark across the screen
BREAK = 0.30                   # where the swell starts to break
TEX = 256                      # side of the periodic noise textures
TEX2 = 352                     # side of the second set; lcm(256, 352) = 2816
ZOOM = 4                       # scene scale: higher = zoomed further out
ORIGIN = -1.0                  # where swells are born, far out beyond the screen
MINOR = 10                     # smaller swells per loop that never reach the sand
# wind chop on open water: (wavelength, slant, crests per loop, height)
CHOP = ((0.110, 0.10, 24, 0.10), (0.074, -0.16, 30, 0.07), (0.052, 0.30, 36, 0.05))
DRY = 10.0                     # seconds for wet sand to dry out
LINE_DRY = 12.0                # seconds for the high-water line to dry out
KNIT = 0.015                   # blend width where one wave's swash meets the next
SEED = 11                      # seed of the wave schedule

DEEP = (24, 62, 68)
TEAL = (70, 140, 136)
WHITE = (232, 244, 240)
SAND_DRY = (104, 70, 46)
SAND_WET = (52, 41, 39)
SPECK = (236, 140, 62)


# --------------------------------------------------------------------------
# noise


def _periodic_value_noise(rng, size, cell):
    """Smooth value noise on a size*size torus, lattice every `cell` pixels."""
    n = size // cell
    lat = [[rng.random() for _ in range(n)] for _ in range(n)]
    out = [0.0] * (size * size)
    for y in range(size):
        gy, fy = divmod(y, cell)
        ty = fy / cell
        ty = ty * ty * (3 - 2 * ty)
        r0, r1 = lat[gy % n], lat[(gy + 1) % n]
        for x in range(size):
            gx, fx = divmod(x, cell)
            tx = fx / cell
            tx = tx * tx * (3 - 2 * tx)
            a = r0[gx % n] + (r0[(gx + 1) % n] - r0[gx % n]) * tx
            b = r1[gx % n] + (r1[(gx + 1) % n] - r1[gx % n]) * tx
            out[y * size + x] = a + (b - a) * ty
    return out


def _fbm(rng, size, cells, gain=0.5):
    layers = [_periodic_value_noise(rng, size, c) for c in cells]
    weights = [gain ** i for i in range(len(cells))]
    total = sum(weights)
    out = [sum(w * layer[i] for w, layer in zip(weights, layers)) / total
           for i in range(size * size)]
    lo, hi = min(out), max(out)
    return [(v - lo) / (hi - lo) for v in out]


def _mulberry32(seed):
    """Tiny seeded PRNG, identical to the one in web/waves.js."""
    state = [seed & 0xFFFFFFFF]

    def rand():
        state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        z = state[0]
        z = ((z ^ (z >> 15)) * (z | 1)) & 0xFFFFFFFF
        z ^= (z + (((z ^ (z >> 7)) * (z | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((z ^ (z >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return rand


class _Rng:
    def __init__(self, seed):
        self.random = _mulberry32(seed)


_RNG = _Rng(7)
LACE = _fbm(_RNG, TEX, (8, 4), 0.7)     # fine foam lace
BLOTCH = _fbm(_RNG, TEX, (32, 16))      # big foam patches
# a second pair with a different period: each texture repeats every 256 or
# 352 texels, but their mix only every 2816, so a wide view never shows tiles
_RNG2 = _Rng(13)
LACE2 = _fbm(_RNG2, TEX2, (8, 4), 0.7)
BLOTCH2 = _fbm(_RNG2, TEX2, (32, 16))


def _mix(a, b):
    """Blend two noise samples, keeping the spread of a single one."""
    v = 0.5 + (a + b - 1.0) * 0.7071
    return 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)


def _grain(x, y):
    """Per-texel white noise from an integer hash: never repeats."""
    h = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFFFF) / 4294967296.0


# --------------------------------------------------------------------------
# geometry


class Grid:
    """Per-cell constants for a terminal of `cols` x `rows`."""

    def __init__(self, cols, rows, zoom=None):
        self.cols, self.rows = cols, rows
        zoom = ZOOM if zoom is None else zoom
        scale = zoom / 2.0                              # zoom 2 = the original framing
        cells = []
        xs = max(cols - 1, 1)
        ys = max(rows - 1, 1)
        for r in range(rows):
            for c in range(cols):
                xn, yn = c / xs, r / ys
                u = 0.56 * xn + 0.44 * yn               # 0 = open sea, 1 = dunes
                u = LOW + (u - LOW) * scale             # zoom out about the shore
                s = int((xn - yn + 1.0) * 127.5)        # along-shore bin 0..255
                nx = c * zoom
                ny = r * 2 * zoom                       # cells are ~2:1 tall
                cells.append((u, s, nx, ny))
        self.cells = cells
        self.grain = [_grain(x, y) for (_, _, x, y) in cells]
        self.sand = [_sand_cell(x, y, g) for (_, _, x, y), g in zip(cells, self.grain)]


def _sand_cell(x, y, g):
    b = _mix(LACE[(y % TEX) * TEX + (x % TEX)], LACE2[(y % TEX2) * TEX2 + (x % TEX2)])
    speck = g > 0.93
    level = 0.15 + 0.6 * b + 0.25 * g
    ch = SAND[min(len(SAND) - 1, int(level * len(SAND)))]
    if speck:
        ch = "o" if g > 0.985 else "*"
    return ch, speck, level


# --------------------------------------------------------------------------
# the wave schedule


class Wave:
    """One wave of the loop; every number comes from a seeded PRNG."""
    __slots__ = ("start", "size", "rush", "back", "appr", "peak", "skew",
                 "travel", "ang", "wl", "c1", "p1", "d1", "c2", "p2", "d2")


def _shape(w, rand, f):
    """A swell's journey in from deep water: how long it takes, the slant of
    its crest, its length, and where along the crest it stands up or fades."""
    w.travel = (22.0 + 4.0 * rand()) * f
    w.ang = 0.24 * (rand() - 0.5)
    w.wl = 0.7 + 0.6 * rand()
    w.c1 = 1.2 + 1.4 * rand()
    w.p1 = 2 * math.pi * rand()
    w.d1 = 6.0 * (rand() - 0.5)
    w.c2 = 3.0 + 3.0 * rand()
    w.p2 = 2 * math.pi * rand()
    w.d2 = 8.0 * (rand() - 0.5)


class Schedule:
    def __init__(self, swell, seconds):
        sets, amp = swell
        # squeeze timings so a short loop still fits every wave's life
        self.f = f = min(1.0, seconds / 40.0, seconds / sets / 7.5)
        self.pre = 33.0 * f            # a swell's whole trip in from deep water
        self.seconds = seconds
        rand = _mulberry32(SEED)
        gaps = [0.6 + 0.8 * rand() for _ in range(sets)]
        total = 0.0
        for g in gaps:                 # plain loop: same rounding as waves.js
            total += g
        self.waves = []
        acc = 0.0
        for k in range(sets):
            w = Wave()
            w.start = seconds * acc / total
            acc += gaps[k]
            # waves come in sets: an envelope swells and fades over the loop
            env = 1.0 + 0.3 * math.sin(2 * math.pi * 2 * w.start / seconds + 0.6)
            w.size = (0.6 + 0.7 * rand()) * env
            w.rush = (1.6 + 0.9 * rand()) * f
            w.back = (5.0 + 2.5 * rand()) * f
            w.appr = (5.0 + 1.5 * rand()) * f
            cyc = 0.5 + 1.2 * rand()
            ph = 2 * math.pi * rand()
            shp = 0.15 + 0.2 * rand()
            bph = 2 * math.pi * rand()
            reach = amp * w.size
            w.peak = [reach * (1 + shp * math.sin(2 * math.pi * cyc * i / 255 + ph))
                      for i in range(256)]
            w.skew = [0.025 * math.sin(2 * math.pi * 1.3 * i / 255 + bph)
                      for i in range(256)]
            self.waves.append(w)
        # a second stream for the swell shapes and the smaller swells, so the
        # breaking waves keep their timing and run-up
        rand = _mulberry32(SEED + 1)
        for w in self.waves:
            _shape(w, rand, f)
        self.minor = []
        for k in range(MINOR):
            w = Wave()
            w.start = seconds * (k + 0.8 * rand()) / MINOR
            w.size = 0.25 + 0.3 * rand()
            w.appr = (3.5 + 1.5 * rand()) * f
            w.rush = w.back = 0.0
            w.peak = None
            bph = 2 * math.pi * rand()
            w.skew = [0.025 * math.sin(2 * math.pi * 1.3 * i / 255 + bph)
                      for i in range(256)]
            _shape(w, rand, f)
            self.minor.append(w)

    def since(self, t, w):
        """Seconds since wave w began its rush (negative while it approaches)."""
        return (t - w.start + self.pre) % self.seconds - self.pre


_SCHEDULES = {}


def schedule(swell):
    key = (swell, SECONDS)
    if key not in _SCHEDULES:
        _SCHEDULES[key] = Schedule(swell, SECONDS)
    return _SCHEDULES[key]


# --------------------------------------------------------------------------
# the four pieces of a frame


def _wobble(t):
    """Along-shore wobble of the waterline per bin; loops with t."""
    w = 2 * math.pi * t / SECONDS
    out = []
    for i in range(256):
        s = i / 255
        out.append(0.022 * math.sin(2 * math.pi * 3 * s + w)
                   + 0.013 * math.sin(2 * math.pi * 7 * s - 2 * w + 1.3)
                   + 0.020 * (BLOTCH[(i // 2) * 7 % TEX * TEX + i % TEX] - 0.5))
    return out


def _arrive(w):
    """How fast a wave's bore is moving when it reaches the low-water mark."""
    return (LOW - 0.015 - BREAK) * 0.7 / w.appr


def _slope(w, p):
    """Starting slope of the run-up easing for a bin whose reach is p."""
    c = _arrive(w) * w.rush / p
    return 3.0 if c > 3.0 else c


def _rise(q, c):
    """Run-up easing: leaves the low-water mark at slope c (the bore's own
    speed), so the foam does not stop and then lurch up the sand, and
    slows to a stop at the top of its reach."""
    return q * (c + q * ((3.0 - 2.0 * c) + q * (c - 2.0)))


def runup(w, dt, i):
    """Wave w's run-up height in bin i, dt seconds after it reached the
    low-water mark, and how much it is rushing (1) rather than draining (0).

    The curve is defined a little before and after the wave's time on the
    sand (below the mark, rising at the bore's speed, then sinking away) so
    that it can be blended smoothly with the waves around it. None when the
    wave plays no part.
    """
    p = w.peak[i]
    if dt < 0:
        h = _arrive(w) * dt
        return (h, 1.0) if h > -2 * KNIT else None
    if dt < w.rush:
        return p * _rise(dt / w.rush, _slope(w, p)), 1.0
    q = (dt - w.rush) / w.back
    if q < 1.0:
        return 0.5 * p * (1 + math.cos(math.pi * q)), 1.0 - _smooth(q / 0.2)
    s = (dt - w.rush - w.back) / (0.25 * w.back)
    return (-2 * KNIT * s * s, 0.0) if s < 1.0 else None


def drift(t, swell):
    """Waterline per along-shore bin and how much the water there is rushing up.

    Each wave rushes up and drains back slowly. Where waves overlap they are
    blended with a smooth maximum (width KNIT), so a new wave's swash meets
    the last backwash, turns it round and carries on up without a corner.
    """
    sched = schedule(swell)
    run = [0.0] * 256
    rushing = [0.0] * 256
    for w in sched.waves:
        dt = sched.since(t, w)
        if dt < -2 * KNIT / _arrive(w) or dt >= w.rush + 1.25 * w.back:
            continue
        for i in range(256):
            hr = runup(w, dt, i)
            if hr is None:
                continue
            h, up = hr
            a = run[i]
            m = 0.5 + 0.5 * (h - a) / KNIT
            if m <= 0.0:
                continue
            if m >= 1.0:
                run[i], rushing[i] = h, up
            else:
                run[i] = a + (h - a) * m + KNIT * m * (1 - m)
                rushing[i] += (up - rushing[i]) * m
    wob = _wobble(t)
    edge = [LOW + run[i] + wob[i] for i in range(256)]
    return edge, rushing


def beach(t, edge, grid):
    """Sand characters and colours; sand the water has left stays wet a while."""
    sched = schedule(SWELL)
    f = sched.f
    dry, line_dry = DRY * f, LINE_DRY * f
    recent = []
    for w in sched.waves:
        back = sched.since(t, w) - w.rush
        if 0 <= back < w.back + max(dry, line_dry):
            recent.append((w, back))
    wob = _wobble(t)
    slow = int(t / SECONDS * TEX)
    slow2 = int(t / SECONDS * TEX2)
    chars, rgb = [], []
    for (u, s, x, y), (ch, speck, level) in zip(grid.cells, grid.sand):
        # height above the low-water mark, measured like the waterline in sea()
        blot = _mix(BLOTCH[((y - slow) % TEX) * TEX + ((x - slow) % TEX)],
                    BLOTCH2[((y - slow2) % TEX2) * TEX2 + ((x - slow2) % TEX2)])
        h = u + 0.06 * (blot - 0.5) - wob[s] - LOW
        wet = min(1.0, max(0.0, (0.03 - h) / 0.06)) * 0.5   # always damp low down
        mark = 0.0
        for w, back in recent:
            p = w.peak[s]
            if h < p:
                # when did this wave's backwash uncover the cell?
                c = 2 * h / p - 1
                c = -1.0 if c < -1 else c
                age = back - w.back * math.acos(c) / math.pi
                if age < dry:
                    a = 0.0 if age < 0 else age / dry
                    k = 1 - a * a * (3 - 2 * a)
                    if k > wet:
                        wet = k
            z = (h - p + 0.004) / 0.012
            if z * z < 9 and back < line_dry:
                k = math.exp(-z * z) * (1 - back / line_dry) ** 2
                if k > mark:
                    mark = k
        if speck:
            k = (1.0 - 0.6 * wet) * (1.0 - 0.6 * mark)
            col = (SPECK[0] * k, SPECK[1] * k, SPECK[2] * k)
        else:
            k = (0.35 + 0.8 * level) * (1.0 - 0.6 * mark)
            col = ((SAND_DRY[0] + (SAND_WET[0] - SAND_DRY[0]) * wet) * k,
                   (SAND_DRY[1] + (SAND_WET[1] - SAND_DRY[1]) * wet) * k,
                   (SAND_DRY[2] + (SAND_WET[2] - SAND_DRY[2]) * wet) * k)
        chars.append(ch)
        rgb.append(col)
    return chars, rgb


def _smooth(x):
    x = 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)
    return x * x * (3 - 2 * x)


def swells(t, sched):
    """Every swell on its way in, as per-along-shore-bin arrays.

    A swell is born at ORIGIN, far out to sea, as a long low hump with
    almost no height. As it crosses open water it shoals: it grows, its
    crest shortens and steepens, its slanted crest swings round to face the
    beach, and the patches where it stands up spread along the crest. Near
    BREAK it tips over, tallest stretches first, turning from a raised hump
    into a line of foam (a bore) that runs in towards the low-water mark,
    then rides on up the sand with its wave's run-up and fades away.
    Returns a list of (pos, height, cap, bore, back, front): per bin the
    crest position, unbroken height, whitecap and breaking foam, then the
    widths of the crest's seaward and shoreward faces.
    """
    out = []
    for w in sched.waves + sched.minor:
        dt = sched.since(t, w)
        if dt >= (w.rush if w.peak is not None else 0.0) or dt < -(w.appr + w.travel):
            continue
        lift = None
        if dt >= 0:                                     # the bore runs on up the sand
            q = dt / w.rush
            lift = [p * _rise(q, _slope(w, p)) for p in w.peak]
            fc = LOW - 0.015
            turn = 0.0
            fade = 1.0 - _smooth(q)
        elif dt < -w.appr:                              # crossing open water
            k = (dt + w.appr + w.travel) / w.travel
            p = k * (1.15 - 0.15 * k)                   # a little faster in deep water
            fc = ORIGIN + (BREAK - ORIGIN) * p
            turn = 1.0 - p
            fade = 1.0
        else:                                           # broken: a bore runs in
            k = (dt + w.appr) / w.appr
            fc = BREAK + (LOW - 0.015 - BREAK) * k * (1.3 - 0.3 * k)
            turn = 0.0
            fade = 1.0 if w.peak is not None else (1.0 - k) * (1.0 - k)
        x = (fc - ORIGIN) / (BREAK - ORIGIN)
        x = 1.0 if x > 1.0 else x
        grow = w.size * x * x
        whiten = 0.45 * w.size * _smooth((x - 0.72) / 0.28)
        back = w.wl * (0.13 - 0.07 * x)
        front = w.wl * (0.10 - 0.07 * x)
        ph1 = w.p1 + w.d1 * x
        ph2 = w.p2 + w.d2 * x
        skew = w.skew
        pos, height, cap, bore = [], [], [], []
        for i in range(256):
            si = i / 255
            q = (0.5 + 0.32 * math.sin(2 * math.pi * w.c1 * si + ph1)
                 + 0.22 * math.sin(2 * math.pi * w.c2 * si + ph2))
            st = _smooth((q - 0.3) / 0.4)               # how much this stretch stands up
            # the tallest stretches break first, further out; weak ones later
            b0 = BREAK - (0.02 + 0.09 * st) * w.size
            brk = _smooth((fc - b0) / (BREAK + 0.06 - b0))
            up = (0.05 + 0.95 * st) * (1.0 - brk)
            height.append(grow * up)
            cap.append(whiten * up)
            bore.append(w.size * brk * fade * (0.25 + 0.75 * st))
            pos.append(fc + skew[i] + w.ang * (si - 0.5) * turn
                       + (lift[i] if lift is not None else 0.0))
        out.append((pos, height, cap, bore, back, front))
    return out


def sea(t, edge, v, foam, swell, grid, chars, rgb):
    """Paint water and foam over the beach wherever the sea currently is."""
    sched = schedule(swell)
    trains = swells(t, sched)

    # noise drifts shoreward; offsets wrap the texture a whole number of
    # times per loop so the animation is seamless
    loop = t / SECONDS
    flow = int(loop * TEX * 3)
    slow = int(loop * TEX * 1)
    side = int(loop * TEX * 1)
    flow2 = int(loop * TEX2 * 3)
    slow2 = int(loop * TEX2 * 1)
    side2 = int(loop * TEX2 * 1)
    top = len(foam) - 1

    for i, (u, s, x, y) in enumerate(grid.cells):
        lace = _mix(LACE[((y - flow) % TEX) * TEX + ((x - flow + side) % TEX)],
                    LACE2[((y - flow2) % TEX2) * TEX2 + ((x - flow2 + side2) % TEX2)])
        blot = _mix(BLOTCH[((y - slow) % TEX) * TEX + ((x - slow) % TEX)],
                    BLOTCH2[((y - slow2) % TEX2) * TEX2 + ((x - slow2) % TEX2)])
        rushing = v[s]
        # ragged waterline: the noise eats into the straight edge
        d = u - edge[s] + 0.06 * (blot - 0.5) + 0.025 * (lace - 0.5)
        if d > 0.0:
            # just-exposed sand glistens as the backwash pulls away
            if rushing < 1.0 and d < 0.03:
                g = (1.0 - d / 0.03) * (1.0 - rushing)
                r0, g0, b0 = rgb[i]
                rgb[i] = (r0 + 45 * g, g0 + 50 * g, b0 + 50 * g)
            continue

        grain = grid.grain[i] - 0.5
        n = 0.5 + 2.0 * (lace - 0.5) + 0.35 * grain     # sharpened lace
        n = 0.0 if n < 0 else (1.0 if n > 1 else n)
        uu = u + 0.03 * (blot - 0.5)
        si = s / 255

        # wind chop: a few small crossing wave trains, each in drifting groups,
        # dying away in the surf zone
        lift = 0.0
        calm = (BREAK + 0.05 - u) / 0.12
        if calm > 0.0:
            calm = 1.0 if calm > 1.0 else calm
            for wl, slant, per, amp in CHOP:
                c = 0.5 + 0.5 * math.cos(2 * math.pi * ((uu + slant * si) / wl - loop * per))
                grp = 0.5 + 0.5 * math.sin(2 * math.pi * ((uu - slant * si) / (6 * wl)
                                                          + 1.7 * si - loop * (per // 12)))
                lift += amp * c * c * grp * calm

        # surf zone: big drifting foam patches, and the swash riding the waterline
        dist = -d
        zone = (u - BREAK) / 0.10
        zone = 0.0 if zone < 0 else (1.0 if zone > 1 else zone)
        patch = (blot - 0.5) / 0.35
        patch = 0.0 if patch < 0 else (1.0 if patch > 1 else patch)
        energy = 0.5 * patch * zone
        energy += 1.2 * math.exp(-dist / (0.07 + 0.05 * rushing))

        # the swells: a raised, brighter hump while unbroken, foam once broken
        for pos, height, cap, bore, back, front in trains:
            z = uu - pos[s]
            if z > 0.3 or z < -0.5:
                continue
            h = height[s]
            if h > 0.0:
                r = z / (front if z > 0 else back)
                g = math.exp(-r * r)
                lift += h * g
                energy += cap[s] * g * g
            h = bore[s]
            if h > 0.0:
                b = pos[s] + 0.04 * (blot - 0.5) - u
                # a bright front with a soft leading edge, and patchy foam
                # left behind it
                if b >= 0.0:
                    energy += h * (math.exp(-b / 0.03)
                                   + (0.1 + 0.5 * blot) * math.exp(-b / 0.16))
                elif b > -0.06:
                    r = b / 0.015
                    energy += h * (1.1 + 0.5 * blot) * math.exp(-r * r)

        # foam breaks up into lace: more energy, more of the lace survives
        if energy > 1.3:
            energy = 1.3
        if lift > 0.5:
            lift = 0.5
        f = energy * 1.1 - 0.8 * (1.0 - n)
        base = 0.08 + 0.14 * n * (0.6 + 0.8 * blot) + lift * (0.35 + 0.4 * n)
        if f < base:
            f = base

        if f > 1.0:
            f = 1.0
        chars[i] = foam[int(f * top + 0.5)]
        if f < 0.45:
            k = f / 0.45
            rgb[i] = (DEEP[0] + (TEAL[0] - DEEP[0]) * k,
                      DEEP[1] + (TEAL[1] - DEEP[1]) * k,
                      DEEP[2] + (TEAL[2] - DEEP[2]) * k)
        else:
            k = (f - 0.45) / 0.55
            rgb[i] = (TEAL[0] + (WHITE[0] - TEAL[0]) * k,
                      TEAL[1] + (WHITE[1] - TEAL[1]) * k,
                      TEAL[2] + (WHITE[2] - TEAL[2]) * k)
    return chars, rgb


def waves(t, grid):
    t %= SECONDS
    edge, v = drift(t, SWELL)
    chars, rgb = beach(t, edge, grid)
    surf = sea(t, edge, v, FOAM, SWELL, grid, chars, rgb)
    return surf


# --------------------------------------------------------------------------
# output


def to_ansi(chars, rgb, cols, rows, color=True, newline="\r\n"):
    """One frame as a string; colour codes only where the colour changes."""
    out = []
    bg = "\x1b[48;2;%d;%d;%dm" % BG
    for r in range(rows):
        row = [bg] if color else []
        last = None
        base = r * cols
        for i in range(base, base + cols):
            ch = chars[i]
            if color and ch != " ":
                cr, cg, cb = rgb[i]
                key = (int(cr) >> 2, int(cg) >> 2, int(cb) >> 2)
                if key != last:
                    last = key
                    row.append("\x1b[38;2;%d;%d;%dm" % (key[0] << 2, key[1] << 2, key[2] << 2))
            row.append(ch)
        out.append("".join(row))
    return newline.join(out)


class Terminal:
    """Alternate screen, hidden cursor, cbreak keys; all undone on exit."""

    def __init__(self):
        self.fd = sys.stdin.fileno() if sys.stdin.isatty() else None
        self.saved = None

    def __enter__(self):
        if self.fd is not None:
            import termios
            import tty
            self.saved = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG)
        sys.stdout.flush()
        return self

    def __exit__(self, *exc):
        sys.stdout.write("\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        if self.saved is not None:
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
        return False

    def key(self):
        if self.fd is None:
            return None
        if select.select([self.fd], [], [], 0)[0]:
            return os.read(self.fd, 1).decode(errors="ignore")
        return None


def _interrupt(*_):
    raise KeyboardInterrupt


def run(args):
    resized = [True]
    # Ctrl-C and kill both unwind through Terminal.__exit__ to restore the screen
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, _interrupt)
    if hasattr(signal, "SIGWINCH"):
        signal.signal(signal.SIGWINCH, lambda *_: resized.__setitem__(0, True))
    grid = None
    size = None
    frame_time = 1.0 / args.fps
    paused, t = False, args.start
    last = time.monotonic()
    with Terminal() as term:
        while True:
            now = time.monotonic()
            if not paused:
                t += (now - last) * args.speed
            last = now
            cur = shutil.get_terminal_size((80, 24))
            if resized[0] or grid is None or cur != size:
                resized[0] = False
                size = cur
                grid = Grid(max(cur.columns, 1), max(cur.lines, 1))
                sys.stdout.write("\x1b[2J")
            chars, rgb = waves(t, grid)
            sys.stdout.write("\x1b[H" + to_ansi(chars, rgb, grid.cols, grid.rows))
            sys.stdout.flush()
            k = term.key()
            if k in ("q", "Q", "\x1b"):
                return
            if k == " ":
                paused = not paused
            delay = frame_time - (time.monotonic() - now)
            if delay > 0:
                time.sleep(delay)


def headless(args):
    cols, rows = args.size
    grid = Grid(cols, rows)
    for n in range(args.frames):
        t = args.start + n / args.fps
        chars, rgb = waves(t, grid)
        sys.stdout.write(to_ansi(chars, rgb, cols, rows, color=not args.no_color, newline="\n"))
        sys.stdout.write("\x1b[0m\n\n" if not args.no_color else "\n\n")


def _size(text):
    w, _, h = text.lower().partition("x")
    return int(w), int(h)


def main(argv=None):
    global SECONDS, SWELL, ZOOM
    ap = argparse.ArgumentParser(description="ASCII ocean waves washing onto a beach.")
    ap.add_argument("--fps", type=float, default=24, help="frames per second (default 24)")
    ap.add_argument("--seconds", type=float, default=SECONDS,
                    help="length of one seamless loop in seconds (default %g)" % SECONDS)
    ap.add_argument("--sets", type=int, default=SWELL[0],
                    help="waves per loop (default %d)" % SWELL[0])
    ap.add_argument("--zoom", type=int, default=ZOOM,
                    help="scene scale; higher shows a wider view (default %d)" % ZOOM)
    ap.add_argument("--speed", type=float, default=1.0, help="time multiplier")
    ap.add_argument("--start", type=float, default=0.0, help="start time in seconds")
    ap.add_argument("--frames", type=int, default=0,
                    help="headless: print N frames to stdout and exit")
    ap.add_argument("--size", type=_size, default=(120, 40),
                    help="headless frame size COLSxROWS (default 120x40)")
    ap.add_argument("--no-color", action="store_true", help="headless: plain text")
    args = ap.parse_args(argv)
    if args.fps <= 0 or args.seconds <= 0 or args.sets < 1 or args.zoom < 1:
        ap.error("--fps and --seconds must be positive, --sets and --zoom at least 1")
    SECONDS = args.seconds
    SWELL = (args.sets, SWELL[1])
    ZOOM = args.zoom
    if args.frames:
        headless(args)
        return
    if not sys.stdout.isatty():
        ap.error("stdout is not a terminal; use --frames N for a headless render")
    try:
        run(args)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
