#!/usr/bin/env python3
"""Independent check of a processed file. Shares no code with nonplanar.py.

usage: verify.py original.gcode changed.gcode [dome R base_h cap_r]
Replays every move and builds a height map while "printing".
"""
import math, re, sys
import numpy as np

C = 0.1
import os
TIP, CONE, HEAD = 0.5, 0.7, float(os.environ.get("HEAD_GAP", 3.5))


def moves(path):
    """Yield (kind, p0, p1, e, layer, part) with arcs cut into short lines."""
    x = y = z = 0.0
    layer, part, ended, feat, width, h = -1, "planar", False, "", .42, .2
    for line in open(path, errors="replace"):
        if line.startswith("; CHANGE_LAYER"): layer += 1
        elif line.startswith("; FEATURE:"): feat = line[10:].strip()
        elif line.startswith("; LINE_WIDTH:"): width = float(line[13:])
        elif line.startswith("; LAYER_HEIGHT:"): h = float(line[15:])
        elif line.startswith("; NONPLANAR_V"): part = "extra"
        elif line.startswith("; NONPLANAR_END"): part = "planar"
        elif layer >= 0 and (line.startswith("; MACHINE_END") or line.startswith("; filament end gcode")): return
        if not re.match(r"G[0-3] ", line): continue
        w = {k: float(v) for k, v in re.findall(r"([XYZEFIJ])(-?\d*\.?\d+)", line.split(";")[0])}
        q = (w.get("X", x), w.get("Y", y), w.get("Z", z)); e = w.get("E", 0.0)
        pts = [(x, y, z), q]
        if line[1] in "23":
            cx, cy = x + w.get("I", 0), y + w.get("J", 0); r = math.hypot(x - cx, y - cy)
            a, b = math.atan2(y - cy, x - cx), math.atan2(q[1] - cy, q[0] - cx)
            s = (b - a) % (2 * math.pi) or 2 * math.pi
            if line[1] == "2": s = -((a - b) % (2 * math.pi) or 2 * math.pi)
            n = max(2, int(abs(s) * r / .3))
            pts = [(cx + r * math.cos(a + s * i / n), cy + r * math.sin(a + s * i / n), z + (q[2] - z) * i / n) for i in range(n + 1)]
        if layer >= 0: yield pts, e, layer, part, feat, width, h
        x, y, z = q


def main():
    old, new = list(moves(sys.argv[1])), list(moves(sys.argv[2]))
    allp = np.array([p for m in old if m[1] > 0 and m[4] not in ("Custom", "Flush") for p in m[0]])
    lo, hi = allp[:, :2].min(0) - 3, allp[:, :2].max(0) + 3
    nx, ny = np.ceil((hi - lo) / C).astype(int)
    size = (ny, nx)
    M = np.zeros(size)
    R = int(5 / C)
    yy, xx = np.mgrid[-R:R + 1, -R:R + 1]; d = np.hypot(xx, yy) * C
    keep = (d <= 5); oy, ox, od = yy[keep], xx[keep], d[keep]
    clr = np.minimum(np.maximum(od - TIP, 0) * CONE, HEAD)
    tipmask = od <= TIP
    ok = True

    def say(name, value, limit, unit="mm"):
        nonlocal ok
        good = value <= limit; ok &= good
        print(f"{'PASS' if good else 'FAIL'}  {name}: {value:.3f} {unit} (limit {limit})")

    # Replay. Dig = how far nozzle/head would push into plastic already there.
    dig = {"extrude": 0.0, "travel": 0.0, "cone": 0.0, "head": 0.0}
    ex_pts = []
    highest = 0.0                        # top of everything printed so far
    for pts, e, layer, part, feat, width, h in new:
        for a, b in zip(pts[:-1], pts[1:]):
            L = math.dist(a[:2], b[:2]); n = max(1, int(L / C))
            t = np.linspace(0, 1, n + 1)
            X, Y, Z = (a[i] + (b[i] - a[i]) * t for i in range(3))
            I, J = ((X - lo[0]) / C).astype(int), ((Y - lo[1]) / C).astype(int)
            inn = (I >= 0) & (J >= 0) & (I < nx) & (J < ny)
            if part == "extra":
                sel = np.flatnonzero(inn)[::3 if L > .5 else 1]
                for k in sel:
                    jj, ii = J[k] + oy, I[k] + ox
                    v = (ii >= 0) & (jj >= 0) & (ii < nx) & (jj < ny)
                    over = M[jj[v], ii[v]] - Z[k] - clr[v]
                    tp = tipmask[v]
                    # Zigzag hops and the final touch-down are meant to touch.
                    key = "travel" if e <= 0 and L > 2 else "extrude"
                    dig[key] = max(dig[key], over[tp].max())
                    dig["cone"] = max(dig["cone"], over[~tp].max())
                dig["head"] = max(dig["head"], highest - Z.min() - HEAD)
            if e > 0 and L > 0:
                if inn.any(): highest = max(highest, Z[inn].max())
                r = max(1, int(width / 2 / C))
                if part == "extra" and feat != "Ironing": ex_pts.append((b, layer))
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        if dx * dx + dy * dy <= r * r:
                            jj, ii = np.clip(J + dy, 0, ny - 1), np.clip(I + dx, 0, nx - 1)
                            np.maximum.at(M, (jj, ii), Z)
    say("nozzle tip digs into print while extruding", dig["extrude"], 0.35)
    say("nozzle tip digs into print while travelling", dig["travel"], 0.0)
    say("nozzle cone digs into print", dig["cone"], 0.35)
    say("head digs into print", dig["head"], 0.0)

    # Kept planar paths must lie on original paths of the same layer.
    def masks(ms):
        out = {}
        for pts, e, layer, part, feat, width, h in ms:
            if e <= 0 or part != "planar": continue
            m = out.setdefault(layer, np.zeros(size, bool))
            for a, b in zip(pts[:-1], pts[1:]):
                t = np.linspace(0, 1, max(2, int(math.dist(a[:2], b[:2]) / C * 2)))
                I = ((a[0] + (b[0] - a[0]) * t - lo[0]) / C).astype(int); J = ((a[1] + (b[1] - a[1]) * t - lo[1]) / C).astype(int)
                v = (I >= 0) & (J >= 0) & (I < nx) & (J < ny); m[J[v], I[v]] = True
        return out
    mo, mn = masks(old), masks(new)
    stray = 0
    for l, m in mn.items():
        o = mo[l].copy()
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)): o |= np.roll(mo[l], (dy, dx), (0, 1))
        stray += (m & ~o).sum()
    say("planar paths off their original route", stray * C, 1.0)
    pe = lambda ms, part: sum(m[1] for m in ms if m[3] == part and (m[1] > 0 and math.dist(m[0][0][:2], m[0][-1][:2]) > 0))
    eo, ep, ee = pe(old, "planar"), pe(new, "planar"), pe(new, "extra")
    skins = bool(ex_pts)
    # Dome only: the last pass must cover the middle of the dome without gaps.
    if len(sys.argv) > 3 and sys.argv[3] == "dome":
        cov = np.zeros(size, bool)
        ironed = any(m[4] == "Ironing" and m[3] == "extra" for m in new)
        for pts, e, layer, part, feat, width, h in new:
            if e > 0 and part == "extra" and (feat == "Ironing" or not ironed):
                for a, b in zip(pts[:-1], pts[1:]):
                    t = np.linspace(0, 1, max(2, int(math.dist(a[:2], b[:2]) / C * 2)))
                    I = ((a[0] + (b[0] - a[0]) * t - lo[0]) / C).astype(int); J = ((a[1] + (b[1] - a[1]) * t - lo[1]) / C).astype(int)
                    r = max(1, round(width / 2 / C))
                    for dy in range(-r, r + 1):
                        for dx in range(-r, r + 1): cov[J + dy, I + dx] = True
        gy, gx = np.mgrid[:ny, :nx] * C
        rr = np.hypot(gx + lo[0] - (lo[0] + hi[0]) / 2, gy + lo[1] - (lo[1] + hi[1]) / 2)
        lim = min(float(sys.argv[6]), float(sys.argv[4]) * math.sin(math.radians(12))) - 1.5
        # Top lines must run along the rings of the dome (0 deg), not across (90).
        ang, wt, cx, cy = [], [], (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
        last = max((k for k, m in enumerate(new) if m[3] == "extra" and m[4] == "Top surface"), default=0)
        ztrue = lambda r: float(sys.argv[5]) + math.sqrt(max(0, float(sys.argv[4]) ** 2 - r * r)) - math.sqrt(float(sys.argv[4]) ** 2 - float(sys.argv[6]) ** 2)
        for pts, e, layer, part, feat, width, h in new:
            if e <= 0 or part != "extra": continue
            (x0, y0, _), (x1, y1, z1) = pts[0], pts[-1]
            r, L = math.hypot(x1 - cx, y1 - cy), math.hypot(x1 - x0, y1 - y0)
            if L < 1e-6 or not 1.5 < r < lim or (feat != "Ironing" and z1 < ztrue(r) - .1): continue
            ang.append(math.degrees(math.asin(min(1, abs((x1 - x0) * ((x0 + x1) / 2 - cx) + (y1 - y0) * ((y0 + y1) / 2 - cy)) / L / math.hypot((x0 + x1) / 2 - cx, (y0 + y1) / 2 - cy))))); wt.append(L)
        say("top lines away from layer boundary direction", float(np.average(ang, weights=wt)), 10, "deg")
        say("gaps in the changed area", (~cov[rr < lim]).mean() * 100, 0.5, "%")
    print(f"      filament: original {eo:.1f} mm, kept {ep:.1f}, added {ee:.1f}, total {100 * (ep + ee) / eo - 100:+.2f}%")
    if skins:                              # ironing alone adds plastic on purpose
        say("plastic amount change", abs(ep + ee - eo) / eo * 100, 3.0, "%")

    if len(sys.argv) > 3 and sys.argv[3] == "dome":
        Rr, base, cr = map(float, sys.argv[4:7]); cx, cy = map(float, sys.argv[7:9]) if len(sys.argv) > 7 else ((lo + hi) / 2)
        p = np.array([[*b] for b, _ in ex_pts]) if skins else np.array([b for m in new if m[3] == "extra" and m[1] > 0 for b in m[0][1:]])
        r = np.hypot(p[:, 0] - cx, p[:, 1] - cy)
        true = base + np.sqrt(np.maximum(Rr ** 2 - r ** 2, 0)) - math.sqrt(Rr ** 2 - cr ** 2)
        off = p[:, 2] - true
        if skins:
            off = off[off > -0.1]          # last skin only
            say("top skin height error, mean", abs(off.mean()), 0.05)
            say("top skin height error, 95% of points", float(np.percentile(abs(off), 95)), 0.08)
        else:
            print(f"      ironing height above true shape: mean {off.mean():.3f}, max {off.max():.3f} mm")
    sys.exit(0 if ok else 1)


main()
