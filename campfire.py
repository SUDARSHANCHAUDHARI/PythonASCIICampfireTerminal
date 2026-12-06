#!/usr/bin/env python3
"""ASCII campfire for the terminal (truecolor, no dependencies).

Run:       python3 campfire.py [--wind calm|breeze|gusty]
Snapshot:  python3 campfire.py --at 20 [--wind MODE]   (one plain-text frame)

Keys:  W wind (calm / breeze / gusty) · L add a log · T shooting star · Space pause · R restart · Q/Esc quit
Mouse: click the fire to add a log (it flares up and throws sparks); click the sky for a shooting star.
Tip:   shrink the terminal font (Cmd -) for more detail; the clearing scales to fit.

The simulation is a line-for-line port of the SIM-START ... SIM-END block in the three.js page
(ThreeJSASCIICampfire/index.html). Keep the two in step. The view is WORLD_H units tall with y up from the
bottom edge; x runs across and the layout scales with the view's width.
"""
import argparse
import math
import os
import re
import select
import shutil
import sys
import time

try:
    import termios
    import tty
except ImportError:  # non-POSIX: run without keyboard or mouse controls
    termios = tty = None

# ---------- simulation (port of the page's SIM block) ----------
TAU = math.tau
WIND_MODES = ["calm", "breeze", "gusty"]
WIND = {"calm": (0.3, 0), "breeze": (2.4, 0.35), "gusty": (6, 0.9)}   # wind (units/s), gust strength
WORLD_H = 60
FAR_BASE, NEAR_BASE = 22, 20.6   # the far and near rows of pines stand on these heights; the clearing is below
FUEL_START, FUEL_MAX, LOG_FUEL, MAX_LOGS, LOG_BURN, EMBER_AT = 1, 1.4, 0.45, 7, 90, 0.12
MAX_SPARKS, BURST, MAX_SMOKE = 500, 70, 160
SHOOT_FIRST, SHOOT_GAP, SHOOT_TRAIL = (4, 9), (9, 20), 16
SKY0, SKY_RATE, MW_OFF, STAR_DENSITY, MAX_STARS = 0.6, 0.0025, -8, 0.16, 8000
FIRE_HIT, STONES, EMBER_COUNT = 8, 14, 90
M32 = 0xFFFFFFFF


def imul(a, b):
    return (a * b) & M32


class Rng:
    """mulberry32, bit for bit the same as the page's rng()."""

    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        t = self.a
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self()


def hash2(x, y):
    h = (imul(x & M32, 374761393) + imul(y & M32, 668265263)) & M32
    h = imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & M32) / 4294967296


def vnoise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u, v = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a, b, c, d = hash2(xi, yi), hash2(xi + 1, yi), hash2(xi, yi + 1), hash2(xi + 1, yi + 1)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def ss(a, b, x):
    t = clamp((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


# ---- the clearing: everything stands at a fraction of the view's width W
def layout(W):
    return Obj(
        W=W,
        fire=(0.5 * W, 9.5),                         # centre x and the height of the fire's base
        tent=(0.2 * W, 13, 17, 11),                  # centre x, base y, width, height
        bench=(0.64 * W, 3.4, 0.84 * W, 5.2, 1.6),   # a log to sit on in front: left end, right end, radius
        pole=(0.86 * W, 82),                         # the sky turns around this point, above the top right corner
        pines=[(0.965 * W, -2, 64, 10.5), (-0.005 * W, -2, 56, 7.5)],   # the two big framing pines: x, base, height, half width
    )


# The edge of the clearing, and the tree line behind it: a near row of tall pines with gaps, a far row of shorter ones,
# and dark undergrowth at their feet. tree_at returns 2 near pine, 1 far pine, 3 undergrowth, 0 open sky.
def clearing_edge(x):
    return NEAR_BASE - 0.3 + 0.8 * vnoise(x * 0.3, 7)


def pine_hit(x, y, row):
    sp, base = (5.2, NEAR_BASE) if row else (2.7, FAR_BASE)
    k = math.floor(x / sp)
    for j in range(k - 1, k + 2):
        if row == 1 and hash2(j, 53) < 0.3:                          # gaps in the near row
            continue
        cx = (j + 0.5 + 0.6 * (hash2(j, 31 + row) - 0.5)) * sp
        h = 9 + 9 * hash2(j, 37) if row else 6 + 6 * hash2(j, 41)
        w = 2.8 + 0.8 * hash2(j, 43) if row else 1.7 + 0.5 * hash2(j, 47)
        q = (y - base) / h
        if q < 0 or q >= 1:
            continue
        tier = q * 5 - math.floor(q * 5)                              # five tiers of boughs, wide at the bottom of each
        hw = w * (1 - q) * (0.6 + 0.4 * (1 - tier)) + 0.15
        if abs(x - cx) < hw:
            return True
    return False


def tree_at(x, y):
    if pine_hit(x, y, 1):
        return 2
    if pine_hit(x, y, 0):
        return 1
    if y < FAR_BASE + 0.8 + 1.4 * vnoise(x * 0.45, 2):
        return 3
    return 0


def sky_band(sim, x, y, ang):
    """The Milky Way's brightness at (x, y) with the sky turned by ang: a soft band with a dark dust lane and star dust."""
    dx, dy, c, s = x - sim.L.pole[0], y - sim.L.pole[1], math.cos(ang), math.sin(ang)
    u, v = dx * c + dy * s, -dx * s + dy * c
    d = v - MW_OFF + 6 * (vnoise(u * 0.03, 1.7) - 0.5)
    b = math.exp(-(d * d) / 64) * (0.45 + 0.55 * vnoise(u * 0.09, v * 0.16))
    rift = d - 1 + 3 * (vnoise(u * 0.06, 4.1) - 0.5)
    b *= 1 - 0.7 * math.exp(-(rift * rift) / 3)
    if b > 0.25 and hash2(math.floor(u * 2.2), math.floor(v * 2.2)) > 0.9:
        b *= 1.9
    return b


def sky_angle(sim):
    return SKY0 + SKY_RATE * sim.t


def make_sim(aspect, seed=1, wind="breeze"):
    Wu = WORLD_H * aspect
    sim = Obj(seed=seed, mode=wind, Wu=Wu, Hu=WORLD_H, t=0.0, r=Rng(seed * 977 + 13), L=layout(Wu), wind=WIND[wind][0],
              lean=0.0, fuel=FUEL_START, flare=0.0, light=0.0, logs=[], logId=0, stones=[], embers=[], stars=[], sparks=[],
              smoke=[], shooting=[], sparkAcc=0.0, smokeAcc=0.0, shootTimer=0.0, shots=0)
    r = sim.r
    fx, fy = sim.L.fire
    for i in range(STONES):
        a = i / STONES * TAU + (r() - 0.5) * 0.25
        rx, ry, shade = 1.1 + 0.5 * r(), 0.7 + 0.35 * r(), 0.8 + 0.4 * r()
        sim.stones.append(Obj(x=fx + 7.2 * math.cos(a), y=fy - 0.2 + 2.2 * math.sin(a), rx=rx, ry=ry, shade=shade,
                              front=math.sin(a) < 0))
    sim.stones.sort(key=lambda st: -st.y)                              # far stones first, so the near ones cover them
    for _ in range(EMBER_COUNT):
        a, rr = r() * TAU, math.sqrt(r())
        sim.embers.append(Obj(x=fx + 5.2 * rr * math.cos(a), y=fy - 0.1 + 1.3 * rr * math.sin(a), ph=r() * 10,
                              size=0.45 + 0.35 * r()))
    for off in (-5.6, -2.6, 2.5, 5.5):
        sim.logs.append(Obj(x0=fx + off + (r() - 0.5) * 0.6, age=20 + r() * 30, id=sim.logId))
        sim.logId += 1
    px, py = sim.L.pole
    rmax, rmin = math.hypot(max(px, Wu - px), py - FAR_BASE), max(0, py - WORLD_H - 1)
    n = min(MAX_STARS, math.floor(STAR_DENSITY * math.pi * (rmax * rmax - rmin * rmin)))
    for _ in range(n):
        rad = math.sqrt(rmin * rmin + r() * (rmax * rmax - rmin * rmin))
        th = r() * TAU
        b = 0.2 + 0.7 * r() ** 3
        sim.stars.append(Obj(rad=rad, th=th, b=b, f=0.8 + 2.5 * r(), ph=r() * TAU, tint=r(), size=0.2 + 0.25 * b))
    sim.shootTimer = r.uniform(SHOOT_FIRST[0], SHOOT_FIRST[1])
    sim.light = fire_light(sim)
    return sim


def set_wind(sim, mode):
    if mode in WIND_MODES:
        sim.mode = mode


def flame_level(sim):
    """How big the flames are: the fuel left, shrinking smoothly to nothing as it burns down to embers, plus a flare."""
    return (min(sim.fuel, FUEL_MAX) if sim.fuel > EMBER_AT else sim.fuel * sim.fuel / EMBER_AT) + 0.45 * sim.flare


def ember_heat(sim):
    return 0.5 + 0.5 * min(1, sim.fuel * 2)


def fire_light(sim):
    return (0.22 * ember_heat(sim) + 0.85 * min(1.3, flame_level(sim))) * (0.86 + 0.14 * vnoise(sim.t * 7, 2.5))


def fire_tint(I):
    """A low fire's light is redder."""
    k = min(1, I)
    return (1, 0.5 + 0.4 * k, 0.22 + 0.35 * k)


def fire_lit(sim, x, y):
    """The fire's light at (x, y), used to light the tent, the stones, the logs and the bench."""
    fx, fy = sim.L.fire
    dx, dy = (x - fx) / 30, (y - fy - 4) / 18
    return sim.light * math.exp(-(dx * dx + dy * dy))


def spawn_spark(sim, burst):
    r, (fx, fy), L = sim.r, sim.L.fire, flame_level(sim)
    x = fx + (r() - 0.5) * (7 if burst else 4)
    y = fy + 0.5 + r() * (4 if burst else 1 + 6 * min(1, L))
    vx = (r() - 0.5) * (8 if burst else 2.5)
    vy = 9 + r() * 14 if burst else 6 + r() * 6
    sim.sparks.append(Obj(x=x, y=y, vx=vx, vy=vy, age=0.0, life=(2 if burst else 1.6) + r() * 2.4, ph=r() * TAU))
    if len(sim.sparks) > MAX_SPARKS:
        sim.sparks.pop(0)


def step_sparks(sim, dt):
    sim.sparkAcc += (1 + 10 * min(1.2, flame_level(sim))) * dt
    while sim.sparkAcc >= 1:
        sim.sparkAcc -= 1
        spawn_spark(sim, False)
    for s in sim.sparks:
        s.vx += (sim.wind * 0.9 - s.vx) * min(1, dt * 1.2)
        s.vy += (4.5 - s.vy) * min(1, dt * 0.9)
        s.x += (s.vx + 1.4 * math.sin(s.age * 6 + s.ph)) * dt
        s.y += s.vy * dt
        s.age += dt
    sim.sparks = [s for s in sim.sparks if s.age < s.life]


def step_smoke(sim, dt):
    r, (fx, fy), L = sim.r, sim.L.fire, flame_level(sim)
    sim.smokeAcc += (1.5 + 3.5 * min(1, L)) * dt
    while sim.smokeAcc >= 1:
        sim.smokeAcc -= 1
        x = fx + (r() - 0.5) * 3
        y = fy + 3 + 11 * min(1.2, L) * (0.6 + 0.4 * r())
        sim.smoke.append(Obj(x=x, y=y, age=0.0, life=7 + 5 * r(), ph=r() * TAU))
        if len(sim.smoke) > MAX_SMOKE:
            sim.smoke.pop(0)
    for p in sim.smoke:
        p.x += (sim.wind * 0.75 * (0.4 + p.age / p.life) + 0.6 * math.sin(p.age * 0.8 + p.ph)) * dt
        p.y += (2.0 + 0.5 * math.sin(p.age * 1.3 + p.ph)) * dt
        p.age += dt
    sim.smoke = [p for p in sim.smoke if p.age < p.life and p.y < sim.Hu + 6]


def launch_star(sim, x, y):
    """A shooting star from (x, y), or from a random point high in the sky. It always draws the same random numbers."""
    r = sim.r
    d = -1 if r() < 0.5 else 1
    ang = 0.3 + r() * 0.45
    sp = 50 + r() * 30
    rx = (0.1 + 0.8 * r()) * sim.Wu
    ry = 44 + r() * 14
    life = 0.55 + r() * 0.45
    sim.shooting.append(Obj(x=rx if x is None else x, y=ry if y is None else y, vx=d * math.cos(ang) * sp,
                            vy=-math.sin(ang) * sp, age=0.0, life=life))
    sim.shots += 1
    return "a shooting star"


def shooting_star(sim):
    return launch_star(sim, None, None)


def step_shooting(sim, dt):
    sim.shootTimer -= dt
    if sim.shootTimer <= 0:
        launch_star(sim, None, None)
        sim.shootTimer = sim.r.uniform(SHOOT_GAP[0], SHOOT_GAP[1])
    for s in sim.shooting:
        s.x += s.vx * dt
        s.y += s.vy * dt
        s.age += dt
    sim.shooting = [s for s in sim.shooting if s.age < s.life]


def add_log(sim):
    if sim.fuel > FUEL_MAX - 0.05:
        return "the fire is full"
    sim.fuel = min(FUEL_MAX, sim.fuel + LOG_FUEL)
    sim.flare = 1
    sim.logs.append(Obj(x0=sim.L.fire[0] + (sim.r() - 0.5) * 9, age=0.0, id=sim.logId))
    sim.logId += 1
    if len(sim.logs) > MAX_LOGS:
        sim.logs.pop(0)
    for _ in range(BURST):
        spawn_spark(sim, True)
    return "log added"


def step_sim(sim, dt):
    sim.t += dt
    gust = WIND[sim.mode][1] * (0.45 * math.sin(sim.t * 0.5) + 0.3 * math.sin(sim.t * 1.9 + 1))
    sim.wind += (WIND[sim.mode][0] * (1 + gust) - sim.wind) * min(1, dt * 0.8)
    sim.lean += (sim.wind * 0.085 + 0.05 * math.sin(sim.t * 1.1) - sim.lean) * min(1, dt * 3)
    sim.fuel = max(0, sim.fuel - (0.003 + 0.004 * sim.fuel) * dt)   # about three minutes from a full fire to embers
    sim.flare = max(0, sim.flare - dt / 1.6)
    for lg in sim.logs:
        lg.age += dt
    sim.light = fire_light(sim)
    step_sparks(sim, dt)
    step_smoke(sim, dt)
    step_shooting(sim, dt)


def poke(sim, x, y):
    """A click at (x, y): on the fire it adds a log; in the open sky it starts a shooting star there."""
    fx, fy = sim.L.fire
    if abs(x - fx) < FIRE_HIT and fy - 3 < y < fy + 20:
        return add_log(sim)
    if y > FAR_BASE and tree_at(x, y) == 0:
        return launch_star(sim, x, y)
    return "click the fire to add a log"


def fire_name(sim):
    return "roaring" if sim.fuel > 1.05 else "burning" if sim.fuel > 0.5 else "low" if sim.fuel > EMBER_AT else "embers"


def status_text(sim):
    return "campfire · %s · fire %s %d%% · logs %d · sparks %d · next shooting star in %d s" % (
        sim.mode, fire_name(sim), math.floor(sim.fuel * 100 + 0.5), len(sim.logs), len(sim.sparks),
        math.ceil(sim.shootTimer))


# ---- drawing as points: push(x, y, r, g, b, size, layer). Layers, back to front: 0 stars and shooting stars, 1 tent,
# stones, logs and bench, 2 smoke, 3 the two big framing pines (static), 4 embers, flames and sparks, 5 soft additive glow.
def in_tri(x, y, a, b, c):
    d1 = (x - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (y - b[1])
    d2 = (x - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (y - c[1])
    d3 = (x - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (y - a[1])
    return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))


def emit_pines(sim, push):
    fx = sim.L.fire[0]
    for k, (px, base, h, w) in enumerate(sim.L.pines):
        y = base
        while y < base + h:
            q = (y - base) / h
            tier = q * 9 - math.floor(q * 9)
            hw = w * (1 - q) * (0.55 + 0.45 * (1 - tier)) * (0.88 + 0.12 * hash2(math.floor(y * 2), k + 5)) + 0.35
            x = px - hw
            while x < px + hw:
                if -1 <= x <= sim.Wu + 1:
                    n = hash2(math.floor(x * 3.3), math.floor(y * 3.3))
                    c = (0.02, 0.03, 0.03) if n > 0.85 else (0.006, 0.01, 0.012)
                    if hw - abs(x - px) < 0.9 and (x - px) * (fx - px) > 0 and y < 40:   # the side toward the fire
                        k2 = 1 - y / 40
                        c = (c[0] + 0.07 * k2, c[1] + 0.03 * k2, c[2] + 0.012 * k2)
                    push(x, y, c[0], c[1], c[2], 0.36, 3)
                x += 0.3
            y += 0.3


def emit_static(sim, push):
    """The parts that never move, drawn once per layout."""
    emit_pines(sim, push)


def emit_stars(sim, push):
    ang, (px, py) = sky_angle(sim), sim.L.pole
    for s in sim.stars:
        th = s.th + ang
        x, y = px + s.rad * math.cos(th), py + s.rad * math.sin(th)
        if x < 0 or x > sim.Wu or y > sim.Hu or y < FAR_BASE:
            continue
        if tree_at(x, y) != 0:
            continue
        b = s.b * (0.6 + 0.4 * math.sin(sim.t * s.f + s.ph))
        c = (0.8, 0.85, 1) if s.tint < 0.7 else (1, 0.85, 0.65) if s.tint < 0.9 else (0.65, 0.75, 1)
        push(x, y, c[0] * b, c[1] * b, c[2] * b, s.size, 0)


def emit_shooting(sim, push):
    for s in sim.shooting:
        a = math.sin(math.pi * s.age / s.life)
        for k in range(SHOOT_TRAIL):
            x, y = s.x - s.vx * k * 0.012, s.y - s.vy * k * 0.012
            if y < FAR_BASE or tree_at(x, y) != 0:
                continue
            f = a * (1 - k / SHOOT_TRAIL) ** 1.5
            push(x, y, 0.95 * f, 0.97 * f, 1.0 * f, 0.6 * (1 - k / (SHOOT_TRAIL * 1.3)), 0)
        if s.y > FAR_BASE and tree_at(s.x, s.y) == 0:
            push(s.x, s.y, 0.25 * a, 0.27 * a, 0.32 * a, 4, 5)


def emit_tent(sim, push):
    (tx, base, w, h), tn = sim.L.tent, fire_tint(sim.light)
    A, B, C = (tx + 1.5, base + h), (tx - w / 2 + 3, base), (tx + w / 2, base)
    A2, B2 = (tx - 5, base + h - 0.6), (tx - w / 2 - 2.5, base + 1.4)
    D, D0, D1 = (tx + 1.5, base + h * 0.7), (tx - 1.6, base), (tx + 4.4, base)   # the open door, a lantern inside
    FAB, lamp = (0.36, 0.2, 0.08), 0.75 + 0.25 * vnoise(sim.t * 1.3, 4.2)
    y = base + 0.15
    while y < base + h:
        x = B2[0]
        while x < C[0]:
            if in_tri(x, y, A, B, C):
                face = -1 if in_tri(x, y, D, D0, D1) else 0.85
            elif in_tri(x, y, B, A, A2) or in_tri(x, y, B, A2, B2):
                face = 0.18
            else:
                x += 0.3
                continue
            if face < 0:
                g = max(0, 1 - math.hypot((x - tx - 1.5) / 3, (y - base - 1.8) / 3)) * lamp
                push(x, y, 0.05 + 0.5 * g, 0.03 + 0.3 * g, 0.015 + 0.08 * g, 0.36, 1)
                x += 0.3
                continue
            lt = fire_lit(sim, x, y) * face
            seam = (0.7 if abs(x - A[0]) < 0.25 else 1) * (0.85 + 0.15 * math.sin((x - A[0]) * 2.2 + (y - base) * 0.4))
            push(x, y, FAB[0] * (0.2 + 3.2 * lt * tn[0]) * seam, FAB[1] * (0.2 + 3.2 * lt * tn[1]) * seam,
                 FAB[2] * (0.2 + 3.2 * lt * tn[2]) * seam, 0.36, 1)
            x += 0.3
        y += 0.3
    for a, b in ((A, (C[0] + 3, base - 0.6)), (A2, (B2[0] - 2.5, base - 0.4))):   # guy ropes
        t = 0
        while t <= 1:
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            lt = fire_lit(sim, x, y)
            push(x, y, 0.06 + 0.4 * lt * tn[0], 0.05 + 0.4 * lt * tn[1], 0.04 + 0.4 * lt * tn[2], 0.22, 1)
            t += 0.02


def emit_stones(sim, push):
    (fx, fy), tn = sim.L.fire, fire_tint(sim.light)
    for st in sim.stones:
        y = st.y - st.ry
        while y < st.y + st.ry:
            x = st.x - st.rx
            while x < st.x + st.rx:
                qx, qy = (x - st.x) / st.rx, (y - st.y) / st.ry
                if qx * qx + qy * qy < 1:
                    inner = (fx - st.x) * (x - st.x) / (abs(fx - st.x) + 1e-6) / st.rx
                    face = clamp(0.25 + 0.5 * qy + 0.35 * inner - (0.2 if st.front else 0), 0, 1)
                    k = st.shade * (0.15 + 2.2 * fire_lit(sim, x, y) * face)
                    push(x, y, 0.2 * k * (0.5 + 0.5 * tn[0]), 0.19 * k * (0.5 + 0.5 * tn[1]),
                         0.18 * k * (0.5 + 0.5 * tn[2]), 0.3, 1)
                x += 0.22
            y += 0.22


def emit_logs(sim, push):
    (fx, fy), heat = sim.L.fire, 0.3 * ember_heat(sim) + 0.7 * min(1, flame_level(sim))
    for lg in sim.logs:
        b = min(1, lg.age / LOG_BURN)
        top, x1, y0 = 7.5 * (1 - 0.5 * b), fx + (lg.x0 - fx) * 0.18, fy - 0.4
        y1 = fy + top
        ln = math.hypot(x1 - lg.x0, y1 - y0)
        n, nx, ny = math.ceil(ln / 0.22 - 1e-9), -(y1 - y0) / ln, (x1 - lg.x0) / ln
        ch = min(1, lg.age / 8)                                       # fresh wood chars black within seconds
        c = (0.3 + (0.035 - 0.3) * ch, 0.19 + (0.03 - 0.19) * ch, 0.1 + (0.028 - 0.1) * ch)
        for a in range(n + 1):
            t = a / n
            x, y = lg.x0 + (x1 - lg.x0) * t, y0 + (y1 - y0) * t
            for o in range(-2, 3):
                crack = hash2(math.floor(t * 14), lg.id * 7 + o + 1) > 0.5   # glowing cracks in the charred wood
                g = heat * (0.45 + 0.55 * vnoise(sim.t * 2.2 + t * 4, lg.id + o * 0.5)) * ch if crack else 0
                push(x + nx * o * 0.22, y + ny * o * 0.22, c[0] + g, c[1] + 0.35 * g * g, c[2] + 0.04 * g, 0.34, 1)


def emit_bench(sim, push):
    (x0, y0, x1, y1, rad), tn, BARK = sim.L.bench, fire_tint(sim.light), (0.16, 0.1, 0.06)
    ln = math.hypot(x1 - x0, y1 - y0)
    n, m = math.ceil(ln / 0.28 - 1e-9), math.ceil(2 * rad / 0.28 - 1e-9)
    nx, ny = -(y1 - y0) / ln, (x1 - x0) / ln
    for a in range(n + 1):
        t = a / n
        for bb in range(m):
            o = (bb / (m - 1) - 0.5) * 2 * rad
            x, y = x0 + (x1 - x0) * t + nx * o, y0 + (y1 - y0) * t + ny * o
            rnd, top = math.sqrt(max(0, 1 - (o / rad) ** 2)), o / rad
            ridge = 1.15 if hash2(math.floor(t * 40), math.floor((o + rad) * 3)) > 0.6 else 0.8
            lt = fire_lit(sim, x, y) * (0.35 + 0.65 * clamp(top * 0.8 + 0.4, 0, 1))
            k = (0.3 * rnd + 4.0 * lt) * ridge
            push(x, y, BARK[0] * k * (0.4 + 0.6 * tn[0]), BARK[1] * k * (0.4 + 0.6 * tn[1]),
                 BARK[2] * k * (0.4 + 0.6 * tn[2]), 0.36, 1)
    lt = fire_lit(sim, x0, y0)                                        # the sawn end, facing the fire, with its rings
    y = y0 - rad
    while y < y0 + rad:
        x = x0 - 0.55 * rad
        while x < x0 + 0.55 * rad:
            rr = math.hypot((x - x0) / (0.55 * rad), (y - y0) / rad)
            if rr < 1:
                k = 0.5 if rr > 0.85 else 0.8 + 0.2 * math.sin(rr * 18)
                f = k * (0.18 + 2.4 * lt)
                push(x, y, 0.42 * f * tn[0], 0.3 * f * tn[1], 0.17 * f * tn[2], 0.3, 1)
            x += 0.22
        y += 0.22


def emit_smoke(sim, push):
    for p in sim.smoke:
        k = p.age / p.life
        a = max(0, math.sin(math.pi * k)) ** 1.5 * 0.5
        w = a * max(0, 1 - p.age / 2.5) * sim.light
        push(p.x, p.y, 0.07 * a + 0.16 * w, 0.07 * a + 0.06 * w, 0.085 * a + 0.012 * w, 2 + 5 * k, 2)


def emit_embers(sim, push):
    eh = ember_heat(sim)
    for i, e in enumerate(sim.embers):
        h = eh * (0.35 + 0.65 * vnoise(sim.t * 1.6 + e.ph, i * 0.37))
        push(e.x, e.y, h, 0.22 * h + 0.3 * h * h, 0.03 * h, e.size, 4)


FLAME = ((0, 1, 0.98, 0.85), (0.2, 1, 0.88, 0.45), (0.42, 1, 0.6, 0.12), (0.68, 0.95, 0.32, 0.04), (1, 0.5, 0.08, 0.02))


def flame_colour(v):
    for i in range(1, len(FLAME)):
        if v <= FLAME[i][0]:
            a, b = FLAME[i - 1], FLAME[i]
            t = (v - a[0]) / (b[0] - a[0])
            return (a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t)
    return (FLAME[4][1], FLAME[4][2], FLAME[4][3])


def emit_flames(sim, push):
    """Seven tongues of fire whose heights and widths dance with noise, leaning with the wind. A point's colour runs
    from white-yellow in the core through orange to red at the tips and edges."""
    L, (fx, f0), FS = flame_level(sim), sim.L.fire, 0.28
    fy = f0 + 1.2
    if L < 0.03:
        return
    tongues, hmax = [], 0
    for k in range(7):
        mult = 1.25 - 0.17 * abs(k - 3)
        x = fx + (k - 3) * 0.85 + 1.0 * (vnoise(sim.t * 1.7, k * 5.3) - 0.5)
        h = (1.5 + 15 * L) * (0.35 + 0.65 * vnoise(sim.t * 2.8, k * 3.1 + 7)) * mult
        w = (0.45 + 0.7 * min(L, 1.2)) * (0.7 + 0.6 * vnoise(sim.t * 1.3, k * 2.3 + 3))
        tongues.append((x, h, w, k))
        hmax = max(hmax, h)
    reach = abs(sim.lean) * hmax * hmax * 0.03 + 0.6
    y = fy - 0.2 + FS / 2
    while y < fy - 0.2 + hmax:
        yy = y - fy + 0.2
        shift = sim.lean * yy * yy * 0.03 + 0.4 * math.sin(yy * 0.7 - sim.t * 5) * yy / hmax
        rowt = []                                                     # each tongue's width at this height, as the page works it out per point
        for tx, th, tw, k in tongues:
            if yy >= th:
                continue
            fr = yy / th
            rowt.append((tx, fr, tw * (1 - fr) ** 0.85 * (1 + 0.25 * math.sin(yy * 2.1 - sim.t * 11 + k * 1.7)) + 0.25 * (1 - fr)))
        x = fx - 7 - reach
        while x < fx + 7 + reach:
            x0 = x - shift
            best = 2
            for tx, fr, hw in rowt:
                e = abs(x0 - tx) / hw
                if e < 1:
                    v = max(fr * 1.05, e * e * 0.9)
                    if v < best:
                        best = v
            if best < 1:
                c = flame_colour(min(1, best))
                push(x, y, c[0], c[1], c[2], FS * 1.25, 4)
            x += FS
        y += FS
    for tx, th, tw, k in tongues:                                     # licks of flame that break off the tips and fade
        ph = sim.t * 1.9 + k * 0.37
        u = ph - math.floor(ph)
        yy, rad = th * (0.8 + 0.55 * u), tw * 0.6 * (1 - u) + 0.15
        cy, cx = fy - 0.2 + yy, tx + sim.lean * yy * yy * 0.03 + 0.5 * math.sin(ph * 3 + k)
        y = cy - rad * 1.8
        while y < cy + rad * 1.8:
            x = cx - rad
            while x < cx + rad:
                qx, qy = (x - cx) / rad, (y - cy) / (rad * 1.8)
                if qx * qx + qy * qy < 1:
                    c = flame_colour(0.6 + 0.4 * u)
                    push(x, y, c[0], c[1], c[2], FS * 1.25, 4)
                x += FS
            y += FS


def emit_sparks(sim, push):
    for s in sim.sparks:
        k = 1 - s.age / s.life
        b = (0.35 + 0.9 * k) * (0.75 + 0.25 * math.sin(s.age * 25 + s.ph))
        push(s.x, s.y, b, (0.45 + 0.5 * k) * b, 0.15 * k * b, 0.5, 4)


def emit_dynamic(sim, push):
    """The parts that move or change, every frame."""
    emit_stars(sim, push)
    emit_shooting(sim, push)
    emit_tent(sim, push)
    emit_stones(sim, push)
    emit_logs(sim, push)
    emit_bench(sim, push)
    emit_smoke(sim, push)
    emit_embers(sim, push)
    emit_flames(sim, push)
    emit_sparks(sim, push)
    (fx, fy), I, L, eh = sim.L.fire, sim.light, flame_level(sim), ember_heat(sim)
    if L > 0.05:
        push(fx, fy + 3 + 3 * min(1, L), 0.6 * I, 0.42 * I, 0.15 * I, 8 + 10 * min(1.2, L), 5)
    push(fx, fy, 0.3 * eh, 0.08 * eh, 0.01 * eh, 11, 5)
    tx, base = sim.L.tent[0], sim.L.tent[1]
    push(tx + 1.5, base + 2, 0.22, 0.12, 0.03, 6, 5)


# ---------- terminal rendering (ports the page's ground shader; static cells are cached) ----------
RAMP = " .,:-~=+*vxo%#&W@"
BG = (4, 6, 14)
SEED = 1
FPS = 24
MIN_W, MIN_H = 40, 16
SKY_ROWS_PER_FRAME = 3   # the Milky Way turns slowly, so a few sky rows are brought up to date each frame
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1000l\x1b[?1006l"   # SGR click reports
MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESC_PREFIX_RE = re.compile(r"\x1b[\[O](<[\d;]*)?")


def mix3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def terrain(sim, x, y):
    """The page's ground shader at one point, without the parts that change: (colour, fire-light weights, open sky)."""
    fx, fy = sim.L.fire
    if y < clearing_edge(x):                                           # the clearing: grass, bare earth and ash by the fire
        s = clamp(1 - y / 30, 0.3, 1)
        alb = mix3((0.012, 0.02, 0.014), (0.03, 0.048, 0.026), vnoise(x / (2.5 * s), y / (1.1 * s)))
        if hash2(math.floor(x * 2.5 / s), math.floor(y * 1.6 / s)) > 0.82:   # tufts of grass
            alb = tuple(c * 1.6 for c in alb)
        alb = tuple(c * (1.15 - 0.5 * y / NEAR_BASE) for c in alb)
        dd = (x - fx) * (x - fx) / 324 + (y - fy) * (y - fy) / 30
        n = 0.85 + 0.3 * vnoise(x * 0.9, y * 1.7)
        alb = mix3((0.05 * n, 0.038 * n, 0.028 * n), alb, ss(0.45, 1.25, dd))
        if dd < 0.1:
            n = 0.8 + 0.4 * vnoise(x * 2, y * 3)
            alb = (0.06 * n, 0.056 * n, 0.052 * n)
        gx, gy = (x - fx) / 26, (y - fy + 0.5) / 9
        w = math.exp(-(gx * gx + gy * gy) * 1.4)
        return alb, (alb[0] * 6 * w + 0.05 * w, alb[1] * 6 * w + 0.02 * w, alb[2] * 6 * w + 0.005 * w), False
    tr = tree_at(x, y)
    ax, ay = (x - fx) / 30, (y - fy) / 18
    w = math.exp(-(ax * ax + ay * ay))
    if tr == 2:
        return (0.006, 0.011, 0.014), (0.08 * w, 0.035 * w, 0.012 * w), False
    if tr == 1:
        return (0.016, 0.028, 0.042), (0.03 * w, 0.012 * w, 0.004 * w), False
    if tr == 3:
        return (0.008, 0.014, 0.012), (0.09 * w, 0.04 * w, 0.012 * w), False
    t = clamp((y - FAR_BASE) / (sim.Hu - FAR_BASE), 0, 1)              # the night sky and the glow over the fire
    col = mix3((0.012, 0.02, 0.04), (0.002, 0.004, 0.012), t ** 0.55)
    g = math.exp(-(y - FAR_BASE) / 3)
    col = (col[0] + 0.012 * g, col[1] + 0.008 * g, col[2] + 0.004 * g)
    kx, ky = (x - fx) / 13, (y - fy - 12) / 12
    w = math.exp(-(kx * kx + ky * ky))
    return col, (0.07 * w, 0.025 * w, 0.006 * w), True


class Canvas:
    """Everything that never moves, worked out once per terminal size: the ground shader's colour and fire-light
    weights for every cell, which cells are open sky (the Milky Way is kept per cell and refreshed a few rows a frame
    as the sky turns), and the two big framing pines stamped into cells."""

    def __init__(self, W, rows, sim):
        self.W, self.rows = W, rows
        self.cu, self.ru = sim.Wu / W, WORLD_H / rows
        self.base, self.fw, self.band, self.sky_rows = [], [], [], []
        for r in range(rows):
            y = (rows - 1 - r + 0.5) * self.ru
            brow, frow, sky = [], [], []
            for c in range(W):
                x = (c + 0.5) * self.cu
                col, fw, is_sky = terrain(sim, x, y)
                brow.append(col)
                frow.append(fw)
                if is_sky:
                    sky.append(c)
            self.base.append(brow)
            self.fw.append(frow)
            self.band.append([0.0] * W)
            self.sky_rows.append(sky)
        self.next_row = 0
        self.refresh_sky(sim, rows)
        self.stamp = {}
        pick = self.stamp

        def push(x, y, r, g, b, size, layer):
            c, rr = self.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                pick[(rr, c)] = (r, g, b)

        emit_static(sim, push)

    def cell(self, x, y):
        return math.floor(x / self.cu), self.rows - 1 - math.floor(y / self.ru)

    def refresh_sky(self, sim, count):
        ang = sky_angle(sim)
        for _ in range(count):
            r = self.next_row
            self.next_row = (self.next_row + 1) % self.rows
            y = (self.rows - 1 - r + 0.5) * self.ru
            band = self.band[r]
            for c in self.sky_rows[r]:
                band[c] = sky_band(sim, (c + 0.5) * self.cu, y, ang)


def render(sim, cv):
    W, rows, cu, ru = cv.W, cv.rows, cv.cu, cv.ru
    I = sim.light
    tn = fire_tint(I)
    kr, kg, kb = I * tn[0], I * tn[1], I * tn[2]
    col = []
    for r in range(rows):
        brow, frow, band = cv.base[r], cv.fw[r], cv.band[r]
        row = []
        for c in range(W):
            cr, cg, cb = brow[c]
            fr, fg, fb = frow[c]
            b = band[c]
            row.append([cr + kr * fr + 0.15 * b, cg + kg * fg + 0.155 * b, cb + kb * fb + 0.2 * b])
        col.append(row)

    layers = ([], [], [], [], [], [])
    emit_dynamic(sim, lambda x, y, r, g, b, size, layer: layers[layer].append((x, y, r, g, b, size)))

    def put(pts):
        for x, y, r, g, b, _ in pts:
            c, rr = cv.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                col[rr][c] = [r, g, b]

    def glow(pts):                                                    # soft additive discs
        for x, y, r, g, b, size in pts:
            rad = size / 2
            ca0, rb = cv.cell(x - rad, y - rad)
            ca1, ra = cv.cell(x + rad, y + rad)
            for rr in range(max(0, ra), min(rows, rb + 1)):
                cy = (rows - 1 - rr + 0.5) * ru
                for c in range(max(0, ca0), min(W, ca1 + 1)):
                    d = math.hypot((c + 0.5) * cu - x, cy - y) / rad
                    if d < 1:
                        f = (1 - d) ** 2
                        cell = col[rr][c]
                        cell[0] += r * f
                        cell[1] += g * f
                        cell[2] += b * f

    put(layers[0])
    put(layers[1])
    glow(layers[2])
    for (rr, c), rgb in cv.stamp.items():
        col[rr][c] = list(rgb)
    for x, y, r, g, b, _ in layers[4]:                                # the fire: the brightest point in a cell wins
        c, rr = cv.cell(x, y)
        if 0 <= c < W and 0 <= rr < rows:
            cell = col[rr][c]
            if max(r, g, b) > max(cell):
                col[rr][c] = [r, g, b]
    glow(layers[5])

    chars, colours = [], []
    n = len(RAMP)
    for row in col:
        crow, ccol = [], []
        for rr, gg, bb in row:
            lum = max(rr, gg, bb)
            idx = int(min(0.999, max(0.0, lum ** 0.75 * 1.1 if lum > 0 else 0.0)) * n)
            crow.append(RAMP[idx])
            k = (0.45 + 0.75 * lum) / max(lum, 1e-3)
            ccol.append((min(255, max(0, int(rr * k * 255))), min(255, max(0, int(gg * k * 255))),
                         min(255, max(0, int(bb * k * 255)))))
        chars.append(crow)
        colours.append(ccol)
    return chars, colours


def status(sim, paused, W, last_click):
    line = " " + status_text(sim) + (" · paused" if paused else "") + (" · " + last_click if last_click else "")
    line += " · W L T click Space R Q"
    return line[:W].ljust(W)


def to_ansi(ch, co, line):
    out = ["\x1b[H", "\x1b[48;2;%d;%d;%dm" % BG]
    last = None
    for crow, ccol in zip(ch, co):
        for s, rgb in zip(crow, ccol):
            if rgb != last:
                out.append("\x1b[38;2;%d;%d;%dm" % rgb)
                last = rgb
            out.append(s)
        out.append("\r\n")
    out.append("\x1b[38;2;125;130;153m" + line)
    return "".join(out)


_pending = ""   # unfinished escape sequence carried over to the next read


def read_keys(fd):
    """Return keys pressed since the last frame: names, plus ("mouse", b, x, y, down) for SGR mouse events."""
    global _pending
    fresh = ""
    while select.select([fd], [], [], 0)[0]:
        chunk = os.read(fd, 64)
        if not chunk:
            break
        fresh += chunk.decode(errors="ignore")
    data, _pending = _pending + fresh, ""
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b":
            if data[i + 1:i + 2] in ("[", "O") and data[i + 2:i + 3] in ("A", "B", "C", "D"):
                i += 3                                   # arrow keys do nothing here
                continue
            m = MOUSE_RE.match(data, i)
            if m:
                keys.append(("mouse", int(m[1]), int(m[2]), int(m[3]), m[4] == "M"))
                i = m.end()
                continue
            if fresh and ESC_PREFIX_RE.fullmatch(data, i):   # split mid-sequence: finish it next frame
                _pending = data[i:]
                break
            if data.startswith("\x1b[<", i):   # malformed mouse report: skip it, never treat it as Esc
                i += 3
                continue
            keys.append("esc")
        else:
            keys.append(data[i].lower())
        i += 1
    return keys


def parse_args(argv):
    ap = argparse.ArgumentParser(description="ASCII campfire for the terminal.")
    ap.add_argument("--at", type=float, metavar="T", help="print one plain-text frame at T seconds and exit")
    ap.add_argument("--wind", choices=WIND_MODES, default="breeze", help="calm, breeze or gusty (default breeze)")
    return ap.parse_args(argv)


def view_size():
    W, H = shutil.get_terminal_size((100, 40))
    return W, H - 1                      # the last row is the status line


def main():
    args = parse_args(sys.argv[1:])
    wind = args.wind

    def new_sim(W, rows):
        return make_sim(W / (rows * 2), SEED, wind)   # a terminal cell is about twice as tall as it is wide

    if args.at is not None:
        W, rows = view_size()
        if W < MIN_W or rows < MIN_H - 1:
            print("Make the terminal at least %dx%d." % (MIN_W, MIN_H))
            return
        sim = new_sim(W, rows)
        while sim.t + 1e-9 < args.at:
            step_sim(sim, min(1 / 30, args.at - sim.t))
        ch, _ = render(sim, Canvas(W, rows, sim))
        print("\n".join("".join(r).rstrip() for r in ch))
        print(status(sim, False, W, "").rstrip())
        return

    out = sys.stdout
    fd = sys.stdin.fileno()
    old = None
    if termios and sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG + (MOUSE_ON if old else ""))
    sim, cv, size, paused, last_click = None, None, None, False, ""
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            dt, last = min(0.1, now - last), now
            W, rows = view_size()
            if (W, rows) != size:
                size = (W, rows)
                out.write("\x1b[2J")
                if W >= MIN_W and rows >= MIN_H - 1:
                    sim = new_sim(W, rows)
                    cv = Canvas(W, rows, sim)
                    last = time.monotonic()        # building the view is not night time
                else:
                    sim = cv = None
            for k in read_keys(fd) if old else []:
                if isinstance(k, tuple):
                    _, b, x, y, down = k
                    if down and not b & 64 and not b & 3 and sim:   # left button press; wheel ignored
                        last_click = poke(sim, (x - 0.5) * cv.cu, (rows - (y - 0.5)) * cv.ru)
                    continue
                if k in ("q", "esc"):
                    return
                if not sim:
                    continue
                if k == " ":
                    paused = not paused
                elif k == "r":
                    sim, last_click = new_sim(W, rows), ""
                    cv.refresh_sky(sim, rows)
                elif k == "w":
                    wind = WIND_MODES[(WIND_MODES.index(wind) + 1) % len(WIND_MODES)]
                    set_wind(sim, wind)
                elif k == "l":
                    last_click = add_log(sim)
                elif k == "t":
                    last_click = shooting_star(sim)
            if not sim:
                out.write("\x1b[H\x1b[38;2;255;255;255mMake the terminal at least %dx%d." % (MIN_W, MIN_H))
                out.flush()
                time.sleep(0.3)
                continue
            if not paused:
                step_sim(sim, dt)
                cv.refresh_sky(sim, SKY_ROWS_PER_FRAME)
            ch, co = render(sim, cv)
            out.write(to_ansi(ch, co, status(sim, paused, W, last_click)))
            out.flush()
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write((MOUSE_OFF if old else "") + "\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
