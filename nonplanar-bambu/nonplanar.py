#!/usr/bin/env python3
"""Non-planar post-processor for Bambu Studio (Bambu Lab A1, 0.4 mm nozzle). V01

Bambu Studio runs this right after slicing (Process > Others > Post-processing
scripts), so "Print plate" sends the changed file.

Modes
  iron    after the print, follow shallow curved tops, fill the steps, iron them
  curved  replace the top skin of shallow curved tops with real curved layers
  both    curved, then iron
  off     leave the file alone
  ask     show a small window on every slice (default)

The surface is rebuilt from the outer walls in the G-code. No STL is needed.
"""
import argparse, hashlib, json, math, os, re, shutil, sys, time, zipfile
from pathlib import Path

VERSION = "V01.1"
MARK = "; NONPLANAR_" + VERSION
HOME = Path.home() / ".nonplanar-bambu"

# Head shape and print settings. MEASURE the head values on your own printer.
DEFAULTS = dict(
    mode="iron",
    max_angle=12.0,       # deg, steeper areas stay planar
    skins=3,              # curved layers, mode curved/both
    tip_radius=0.5,       # mm, flat end of the nozzle
    cone_clear=0.7,       # mm of free height gained per mm away from the tip
    head_clear=3.5,       # mm from nozzle tip up to the lowest part of the head
    head_radius=73.0,     # mm, A1 profile extruder_clearance_max_radius
    skin_speed=40.0,      # mm/s
    iron_speed=30.0,      # mm/s
    iron_spacing=0.15,    # mm
    iron_flow=0.015,      # mm of extra plastic height while ironing
    min_area=15.0,        # mm2, smaller patches are ignored
    flat_width=8.0,       # mm, wider steps count as truly flat
)

MODEL = {"Inner wall", "Outer wall", "Overhang wall", "Sparse infill", "Top surface",
         "Bottom surface", "Internal solid infill", "Floating vertical shell",
         "Gap infill", "Bridge", "Internal Bridge", "Ironing"}
IGNORE = {"Custom", "Flush", "Undefined"}


class Refuse(Exception):
    """The file cannot be processed safely."""


def import_libs():
    global np, ndi, contourpy, Image, ImageDraw
    try:
        import numpy as np, contourpy
        import scipy.ndimage as ndi
        from PIL import Image, ImageDraw
    except ImportError as e:
        raise Refuse(f"Missing Python package: {e.name}. Run: "
                     f'"{sys.executable}" -m pip install numpy scipy contourpy pillow')


# ---------------------------------------------------------------- G-code input

WORD = re.compile(r"([A-Z])(-?(?:\d+\.?\d*|\.\d+))")


def words(line):
    return {k: float(v) for k, v in WORD.findall(line.split(";", 1)[0])}


def arc_points(x0, y0, x1, y1, i, j, cw, tol=0.01):
    cx, cy = x0 + i, y0 + j
    r = math.hypot(i, j)
    if r < 1e-6:
        return [(x0, y0), (x1, y1)]
    a0, a1 = math.atan2(y0 - cy, x0 - cx), math.atan2(y1 - cy, x1 - cx)
    sweep = a1 - a0
    if cw and sweep >= -1e-9:
        sweep -= 2 * math.pi
    if not cw and sweep <= 1e-9:
        sweep += 2 * math.pi
    n = max(1, math.ceil(abs(sweep) / (2 * math.acos(max(0.0, 1 - min(tol / r, 1))))))
    pts = [(cx + r * math.cos(a0 + sweep * k / n), cy + r * math.sin(a0 + sweep * k / n))
           for k in range(n)]
    pts[0] = (x0, y0)
    return pts + [(x1, y1)]


class Parsed:
    """Extrusions, layers and settings read from a Bambu Studio G-code file."""

    def __init__(self, lines):
        self.lines = lines
        self.cfg = {}
        self.ztop, self.height = [], []
        self.ext = []          # (line, layer, feature, width, points, e)
        feature, width, layer = "Undefined", 0.42, -1
        x = y = z = 0.0
        relative_e, self.end = None, None
        for n, line in enumerate(lines):
            c = line[:1]
            if c == "G":
                g = line[1:3]
                if g not in ("0 ", "1 ", "2 ", "3 "):
                    if line.startswith("G91"):
                        if layer >= 0 and self.end is None:
                            raise Refuse("Relative XYZ moves (G91) inside the print.")
                    continue
                w = words(line)
                nx, ny = w.get("X", x), w.get("Y", y)
                e = w.get("E", 0.0)
                if e > 0 and layer >= 0 and self.end is None and (
                        nx != x or ny != y or g in ("2 ", "3 ")):
                    if g in ("2 ", "3 "):
                        if "P" in w and w["P"] > 1:
                            raise Refuse("Multi-turn printing arc is not supported.")
                        pts = arc_points(x, y, nx, ny, w.get("I", 0), w.get("J", 0), g == "2 ")
                    else:
                        pts = [(x, y), (nx, ny)]
                    self.ext.append((n, layer, feature, width, pts, e))
                x, y, z = nx, ny, w.get("Z", z)
            elif c == ";":
                if line.startswith("; FEATURE:"):
                    feature = line[10:].strip()
                elif line.startswith("; LINE_WIDTH:"):
                    width = float(line[13:])
                elif line.startswith("; CHANGE_LAYER"):
                    layer += 1
                elif line.startswith("; Z_HEIGHT:"):
                    zt = float(line[11:])
                    if self.ztop and zt <= self.ztop[-1]:
                        raise Refuse("Print sequence must be 'By layer', not 'By object'.")
                    self.ztop.append(zt)
                    self.height.append(zt - (self.ztop[-2] if len(self.ztop) > 1 else 0))
                elif line.startswith("; MACHINE_END_GCODE_START") or (
                        # OrcaSlicer has no end marker, only this comment
                        line.startswith("; filament end gcode") and layer >= 0):
                    self.end = self.end or n
                elif " = " in line:
                    k, v = line[1:].split(" = ", 1)
                    self.cfg.setdefault(k.strip(), v.strip())
            elif c == "M":
                if self.end is None:
                    if line.startswith("M83"):
                        relative_e = True
                    elif line.startswith("M82"):
                        relative_e = False
            elif c == "T" and self.ext and self.end is None:
                m = re.match(r"T(\d+)\s*(;|$)", line)
                if m and int(m[1]) < 64:           # higher numbers are printer commands
                    raise Refuse("Multi-colour prints are not supported in " + VERSION + ".")
        if not self.ztop or self.end is None:
            raise Refuse("Not a Bambu Studio G-code file (layer or end markers missing).")
        if len(self.ztop) != layer + 1:
            raise Refuse("Layer markers do not match.")
        if not relative_e:
            raise Refuse("Relative extrusion (M83) is required.")
        if self.cfg.get("spiral_mode") == "1":
            raise Refuse("Spiral vase mode is not supported.")

    def num(self, key, default):
        try:
            v = float(self.cfg[key].split(",")[0].strip('" %'))
            return default if math.isnan(v) else v
        except (KeyError, ValueError):
            return default


# ------------------------------------------------------------ height maps

class Grid:
    def __init__(self, exts):
        p = np.array([q for e in exts for q in e[4]])
        lo, hi = p.min(0) - 2, p.max(0) + 2
        size = hi - lo
        self.c = 0.1 if size.max() <= 130 else 0.15 if size.max() <= 190 else 0.2
        self.x0, self.y0 = lo
        self.w, self.h = (int(math.ceil(s / self.c)) for s in size)
        self.shape = (self.h, self.w)

    def ij(self, x, y):
        """Fractional column and row; cell centres are whole numbers."""
        return (x - self.x0) / self.c - 0.5, (y - self.y0) / self.c - 0.5

    def sample(self, arr, x, y, order=1):
        i, j = self.ij(np.asarray(x), np.asarray(y))
        return ndi.map_coordinates(arr, [j, i], order=order, mode="nearest")


class Canvas:
    def __init__(self, grid):
        self.g = grid
        self.img = Image.new("1", (grid.w, grid.h))
        self.d = ImageDraw.Draw(self.img)

    def px(self, pts):
        return [self.g.ij(x, y) for x, y in pts]

    def line(self, pts, width):
        self.d.line(self.px(pts), fill=1, width=max(1, round(width / self.g.c)))

    def array(self):
        return np.array(self.img, dtype=bool)


def fill_loops(grid, loops):
    """Even-odd fill of closed wall centre lines, plus half a line width."""
    acc = np.zeros(grid.shape, bool)
    outline = Canvas(grid)
    for pts, width, closed in loops:
        outline.line(pts, width)
        if closed and len(pts) > 2:
            p = np.array(outline.px(pts))
            lo = np.maximum(np.floor(p.min(0)).astype(int) - 1, 0)
            hi = np.minimum(np.ceil(p.max(0)).astype(int) + 2, (grid.w, grid.h))
            im = Image.new("1", tuple(int(v) for v in hi - lo))
            ImageDraw.Draw(im).polygon([tuple(q) for q in (p - lo)], fill=1)
            acc[lo[1]:hi[1], lo[0]:hi[0]] ^= np.array(im, dtype=bool)
    return acc | outline.array()


def wall_loops(exts):
    """Join outer wall moves into loops, per layer."""
    layers, cur = {}, None

    def flush():
        if cur:
            layer, width, pts = cur
            gap = math.dist(pts[0], pts[-1])
            layers.setdefault(layer, []).append((pts, width, gap < 1.0))
    for _, layer, feat, width, pts, _ in exts:
        if feat not in ("Outer wall", "Overhang wall"):
            flush(); cur = None
            continue
        if cur and cur[0] == layer and math.dist(cur[2][-1], pts[0]) < 0.02:
            cur[2].extend(pts[1:])
        else:
            flush()
            cur = (layer, width, list(pts))
    flush()
    return layers


class Surface:
    """Top view of the part: step map T, smooth surface H and its slope."""

    def __init__(self, g, P, opt):
        self.grid = grid = g
        z = self.z = np.array(P.ztop)
        lh = np.array(P.height)
        zmid = z - lh / 2          # the slicer cuts the model at mid-layer
        self.T = T = np.full(grid.shape, -1, np.int32)
        for layer, loops in sorted(wall_loops(P.ext).items()):
            T[fill_loops(grid, loops)] = layer
        other = Canvas(grid)
        self.M = np.where(T >= 0, z[np.maximum(T, 0)], 0.0)
        last = None
        for _, layer, feat, width, pts, _ in P.ext:
            if feat in MODEL or feat in IGNORE:
                continue
            if last is not None and layer != last:
                self.M[other.array()] = np.maximum(self.M, z[last])[other.array()]
                other = Canvas(grid)
            last = layer
            other.line(pts, width)
        if last is not None:
            a = other.array()
            self.M[a] = np.maximum(self.M, z[last])[a]

        H = np.full(grid.shape, np.nan)
        tan = np.full(grid.shape, np.inf)
        W = np.full(grid.shape, np.nan)
        caps, c = [], grid.c
        eight = np.ones((3, 3), bool)
        for l in range(1, len(z)):
            mask = T == l
            if not mask.any():
                continue
            lab, _ = ndi.label(mask, eight)
            for k, sl in enumerate(ndi.find_objects(lab), 1):
                sl = tuple(slice(max(s.start - 2, 0), s.stop + 2) for s in sl)
                comp = lab[sl] == k
                if comp.sum() * c * c < 0.3:
                    continue
                t = T[sl]
                edge = ndi.binary_dilation(comp, eight) & ~comp
                low, up = edge & (t < l), edge & (t > l)
                if low.any() and up.any():
                    dl, il = ndi.distance_transform_edt(~low, return_indices=True)
                    du, iu = ndi.distance_transform_edt(~up, return_indices=True)
                    dl, du = (np.maximum(d[comp] - 0.5, 0) * c for d in (dl, du))
                    gl = t[il[0][comp], il[1][comp]] == l - 1
                    gu = t[iu[0][comp], iu[1][comp]] == l + 1
                    wide = np.maximum(dl + du, c)
                    dz = zmid[l + 1] - zmid[l]
                    ok = (gl & gu & (wide <= opt["flat_width"])) | ((gl | gu) & (wide <= 2.0))
                    h = H[sl]; h[comp] = np.where(ok, zmid[l] + dz * dl / wide, np.nan)
                    s = tan[sl]; s[comp] = np.where(ok, dz / wide, np.inf)
                    w = W[sl]; w[comp] = wide
                elif low.any() or up.any():
                    caps.append((l, sl, comp, edge, low.any()))
        # Hill tops and bowl bottoms: continue the curve of the ring next to them.
        for l, sl, comp, edge, hill in caps:
            step = -1 if hill else 1
            if not 0 <= l + step < len(z):
                continue
            t = T[sl]
            near = edge & (t == l + step)
            if near.sum() < 0.6 * edge.sum():
                continue
            ring = W[sl][near]
            ring = ring[np.isfinite(ring)]
            if not len(ring):
                continue
            d = np.maximum(ndi.distance_transform_edt(~edge)[comp] - 0.5, 0) * c
            r1, w1 = d.max(), float(np.median(ring))
            if r1 <= 0 or r1 > 4 * w1:
                continue           # a real flat area
            dz = abs(zmid[l + step] - zmid[l])
            a = min(dz, dz * r1 ** 2 / ((r1 + w1) ** 2 - r1 ** 2))
            base = zmid[l] if hill else zmid[l + 1]
            bump = a * (1 - (1 - d / r1) ** 2)
            h = H[sl]; h[comp] = base + bump if hill else base - bump
            s = tan[sl]; s[comp] = 2 * a / r1 * (1 - d / r1)
        ok = np.isfinite(H)
        self.H = self.smooth(H, ok, 0.35)
        self.tan = tan
        self.ok = ok

    def smooth(self, a, mask, sigma_mm):
        s = sigma_mm / self.grid.c
        num = ndi.gaussian_filter(np.where(mask, a, 0.0), s)
        den = ndi.gaussian_filter(mask.astype(float), s)
        return np.where(mask, num / np.maximum(den, 1e-6), np.nan)


def disc(radius_cells):
    r = int(math.floor(radius_cells))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    return np.hypot(xx, yy)


def pool(a, f):
    h, w = (-(-s // f) for s in a.shape)
    b = np.full((h * f, w * f), a.min())
    b[:a.shape[0], :a.shape[1]] = a
    return b.reshape(h, f, w, f).max((1, 3))


def tip_height(grid, M, opt):
    """Lowest nozzle height at which the flat tip does not dig into M."""
    d = disc(opt["tip_radius"] / grid.c)
    return ndi.maximum_filter(M, footprint=d <= opt["tip_radius"] / grid.c, mode="nearest")


def cone_height(grid, M, opt, reach=1.2):
    """Like tip_height, but with the first bit of the nozzle cone."""
    d = disc(reach / grid.c) * grid.c
    lift = np.maximum(d - opt["tip_radius"], 0) * opt["cone_clear"]
    return ndi.grey_dilation(M, footprint=d <= reach, structure=-lift, mode="nearest")


def head_height(grid, M, opt):
    """Lowest nozzle heights (cone, head) at which the hot end clears M."""
    def run(cell_mm, r_min, r_max, clear):
        f = max(1, round(cell_mm / grid.c))
        cell = f * grid.c
        slack = 1.42 * cell if f > 1 else 0        # pooled cells: assume nearest corner
        small = pool(M, f)
        r_max = min(r_max, max(small.shape) * cell)
        d = disc((r_max + slack) / cell + 1) * cell
        near = np.maximum(d - slack, 0)
        foot = (near <= r_max) & (d + slack >= r_min)
        out = ndi.grey_dilation(small, footprint=foot, structure=-clear(near), mode="nearest")
        return np.repeat(np.repeat(out, f, 0), f, 1)[:M.shape[0], :M.shape[1]]
    hc, tip, cone = opt["head_clear"], opt["tip_radius"], opt["cone_clear"]
    knee = tip + hc / cone

    def slope(r):
        return np.minimum(np.maximum(r - tip, 0) * cone, hc)
    return (np.maximum(run(grid.c, 0, 2.0, slope), run(0.4, 2.0, knee, slope)),
            run(2.0, knee, opt["head_radius"], lambda r: np.full(r.shape, hc)))


def clean(grid, mask, min_area, r_mm=0.4):
    m = np.pad(mask, 1)
    d = ndi.distance_transform_edt(m) * grid.c
    core = d > r_mm
    m = m & (ndi.distance_transform_edt(~core) * grid.c <= r_mm)
    lab, n = ndi.label(m)
    if n:
        area = np.bincount(lab.ravel()) * grid.c ** 2
        area[0] = 0
        m = area[lab] >= min_area
    return m[1:-1, 1:-1]


def inside_distance(grid, mask):
    return ndi.distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1] * grid.c


# ------------------------------------------------------------ tool paths

def raster(grid, mask, spacing, angle):
    """Zigzag chains of (n, 2) points covering mask."""
    if not mask.any():
        return []
    jj, ii = np.nonzero(mask)
    x, y = grid.x0 + (ii + 0.5) * grid.c, grid.y0 + (jj + 0.5) * grid.c
    ca, sa = math.cos(angle), math.sin(angle)
    u, v = x * ca + y * sa, -x * sa + y * ca
    us = np.arange(u.min() - 0.2, u.max() + 0.2, 0.1)
    rows = []
    for vv in np.arange(v.min() + spacing / 2, v.max() + 1e-9, spacing):
        hit = grid.sample(mask.astype(np.uint8), us * ca - vv * sa, us * sa + vv * ca, 0) > 0
        e = np.flatnonzero(np.diff(np.r_[0, hit.astype(np.int8), 0]))
        rows.append((vv, [(us[a], us[b - 1]) for a, b in zip(e[::2], e[1::2]) if b - a >= 4]))
    chains = []
    for r in range(len(rows)):
        while rows[r][1]:
            run, chain, q, fwd = rows[r][1].pop(0), [], r, True
            while run:
                a, b = run if fwd else run[::-1]
                n = max(1, math.ceil(abs(b - a) / 0.6))
                s, vv = np.linspace(a, b, n + 1), rows[q][0]
                chain.append(np.c_[s * ca - vv * sa, s * sa + vv * ca])
                q, fwd, prev, run = q + 1, not fwd, run, None
                if q < len(rows):
                    for cand in rows[q][1]:
                        if cand[0] < prev[1] and cand[1] > prev[0] and \
                                abs(cand[0 if fwd else 1] - b) < 1.5:
                            run = cand
                            rows[q][1].remove(cand)
                            break
            chains.append(chain)
    return chains


def contours(grid, dist, level):
    gen = contourpy.contour_generator(z=np.pad(dist, 1))
    out = []
    for p in gen.lines(level):
        p = np.c_[grid.x0 + (p[:, 0] - 0.5) * grid.c, grid.y0 + (p[:, 1] - 0.5) * grid.c]
        seg = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
        if seg[-1] < 1.5:
            continue
        s = np.linspace(0, seg[-1], max(4, math.ceil(seg[-1] / 0.5)) + 1)
        out.append([np.c_[np.interp(s, seg, p[:, 0]), np.interp(s, seg, p[:, 1])]])
    return out


class Writer:
    def __init__(self, P, grid, safe, top, opt):
        self.g, self.safe, self.top = grid, safe, top
        d = P.num("filament_diameter", 1.75)
        self.e_mm3 = P.num("filament_flow_ratio", 1.0) / (math.pi * d * d / 4)
        self.vmax = P.num("filament_max_volumetric_speed", 12.0)
        self.retract = P.num("filament_retraction_length", P.num("retraction_length", 0.8))
        self.out, self.pos, self.retracted = [], None, False
        self.volume = self.seconds = 0.0

    def add(self, s):
        self.out.append(s + "\n")

    def pull(self):
        if not self.retracted:
            self.add(f"G1 E-{self.retract:g} F1800")
            self.retracted = True

    def travel(self, p):
        """Lift over everything on the way, then come down."""
        self.pull()
        if self.pos is None:
            zt = self.top + 1.0
            self.add(f"G1 Z{zt:.3f} F1200")
        else:
            n = max(2, int(math.dist(self.pos[:2], p[:2]) / 0.2) + 1)
            xs, ys = np.linspace(self.pos[0], p[0], n), np.linspace(self.pos[1], p[1], n)
            zt = max(float(self.g.sample(self.safe, xs, ys, 0).max()), self.pos[2], p[2]) + 0.6
            self.add(f"G1 Z{zt:.3f} F1200")
            self.seconds += math.dist(self.pos[:2], p[:2]) / 200 + 0.3
        self.add(f"G1 X{p[0]:.3f} Y{p[1]:.3f} F12000")
        self.add(f"G1 Z{p[2]:.3f} F1200")
        self.add(f"G1 E{self.retract:g} F1800")
        self.retracted, self.pos = False, tuple(p)

    def chain(self, chain, zmap, gapmap, spacing, speed):
        first = True
        for pts in chain:
            z = self.g.sample(zmap, pts[:, 0], pts[:, 1])
            mid = (pts[1:] + pts[:-1]) / 2
            gap = np.maximum(self.g.sample(gapmap, mid[:, 0], mid[:, 1]), 0)
            if first:
                self.travel((*pts[0], z[0]))
                first = False
            else:                    # short hop to the next zigzag line
                self.add(f"G1 X{pts[0, 0]:.3f} Y{pts[0, 1]:.3f} Z{z[0]:.3f} F{speed * 60:.0f}")
            length = np.hypot(*np.diff(pts, axis=0).T)
            vol = gap * spacing * length
            for i in range(len(length)):
                if length[i] < 1e-4:
                    continue
                v = min(speed, self.vmax * 0.8 * length[i] / max(vol[i], 1e-9))
                self.add(f"G1 X{pts[i + 1, 0]:.3f} Y{pts[i + 1, 1]:.3f} Z{z[i + 1]:.3f} "
                         f"E{vol[i] * self.e_mm3:.5f} F{v * 60:.0f}")
                self.seconds += length[i] / v
            self.volume += float(vol.sum())
            self.pos = (*pts[-1], float(z[-1]))


# ------------------------------------------------------------ G-code cutting

def cut_extrusions(P, grid, cut_z):
    """Drop printed moves above cut_z. Returns {line: replacement} and kept moves."""
    repl, kept = {}, []
    flat = np.where(np.isfinite(cut_z), cut_z, np.inf)
    for rec in P.ext:
        n, layer, feat, width, pts, e = rec
        if feat not in MODEL:
            kept.append(rec)
            continue
        a = np.array(pts)
        seg = np.hypot(*np.diff(a, axis=0).T)
        cum = np.r_[0, np.cumsum(seg)]
        if cum[-1] <= 0:
            kept.append(rec)
            continue
        m = max(2, math.ceil(cum[-1] / grid.c) + 1)
        s = np.linspace(0, cum[-1], m)
        xs, ys = np.interp(s, cum, a[:, 0]), np.interp(s, cum, a[:, 1])
        drop = grid.sample(flat, xs, ys, 0) < P.ztop[layer] - 1e-6
        if not drop.any():
            kept.append(rec)
            continue
        pieces = []
        b = np.flatnonzero(np.diff(drop.astype(np.int8)))
        bounds = np.r_[0, (s[b] + s[b + 1]) / 2 if len(b) else [], cum[-1]]
        state = bool(drop[0])
        for s0, s1 in zip(bounds[:-1], bounds[1:]):
            if not state and s1 - s0 > 0.15:
                inner = cum[(cum > s0 + 1e-6) & (cum < s1 - 1e-6)]
                ss = np.r_[s0, inner, s1]
                q = np.c_[np.interp(ss, cum, a[:, 0]), np.interp(ss, cum, a[:, 1])]
                pieces.append((q, e * np.diff(ss) / cum[-1]))
                kept.append((n, layer, feat, width, [tuple(v) for v in q], 0))
            state = not state
        repl[n] = pieces
    return repl, kept


def rewrite(P, repl, retract, extra):
    """Write the cut file and put the extra block before the end G-code."""
    out, feed = [], 6000.0
    x = y = 0.0              # where the original file is
    gap = False              # head is not at (x, y) because moves were dropped
    last = max(e[0] for e in P.ext)

    def go(px, py, dist):
        if dist > 2:
            out.append(f"G1 E-{retract:g} F1800\n")
        out.append(f"G1 X{px:.3f} Y{py:.3f} F12000\n")
        if dist > 2:
            out.append(f"G1 E{retract:g} F1800\n")
        out.append(f"G1 F{feed:g}\n")
    hx = hy = 0.0            # where the head really is
    for n, line in enumerate(P.lines):
        if n == P.end:
            out.extend(extra)
        is_move = line[:3] in ("G0 ", "G1 ", "G2 ", "G3 ")
        if not is_move:
            out.append(line)
            continue
        if last < n < P.end:
            continue         # final wipe: the extra block does its own retract
        w = words(line)
        nx, ny = w.get("X", x), w.get("Y", y)
        feed = w.get("F", feed)
        if n in repl:
            if "F" in w:
                out.append(f"G1 F{feed:g}\n")
            for q, es in repl[n]:
                d = math.dist((hx, hy), q[0])
                if d > 0.01:
                    go(*q[0], d)
                for p, ev in zip(q[1:], es):
                    out.append(f"G1 X{p[0]:.3f} Y{p[1]:.3f} E{ev:.5f}\n")
                hx, hy = q[-1]
            gap = math.dist((hx, hy), (nx, ny)) > 0.01
        else:
            plain = "X" in w and "Y" in w and "E" not in w and line[1] in "01"
            if gap and not plain:
                go(x, y, math.dist((hx, hy), (x, y)))
                gap = False
            out.append(line)
            if "X" in w or "Y" in w:
                hx, hy, gap = nx, ny, False
        x, y = nx, ny
    return out


# ------------------------------------------------------------ main steps

def solid_top(P, grid, kept):
    """Top of the solid plastic that is left after cutting."""
    R = np.zeros(grid.shape)
    by_layer = {}
    for rec in kept:
        if rec[2] in MODEL and rec[2] != "Sparse infill":
            by_layer.setdefault(rec[1], []).append(rec)
    for layer in sorted(by_layer):
        cv = Canvas(grid)
        for rec in by_layer[layer]:
            cv.line(rec[4], rec[3] + grid.c)
        R[ndi.binary_closing(cv.array(), iterations=2)] = P.ztop[layer]
    return R


def process(lines, opt, log):
    """Return new lines, or None when there is nothing to do."""
    if any(l.startswith("; NONPLANAR_") for l in lines):
        log("File was already processed. Left alone.")
        return None
    P = Parsed(lines)
    model, nozzle = P.cfg.get("printer_model", "?"), P.num("nozzle_diameter", 0)
    if model != "Bambu Lab A1" or abs(nozzle - 0.4) > 1e-6:
        raise Refuse(f"Made for Bambu Lab A1 with 0.4 nozzle. This file: {model}, {nozzle:g} mm.")
    ext = [e for e in P.ext if e[2] not in IGNORE]
    if not ext:
        raise Refuse("No printed moves found.")
    grid = Grid(ext)
    S = Surface(grid, P, opt)
    lh = float(np.median(P.height[1:])) if len(P.height) > 1 else P.height[0]
    curved, iron = opt["mode"] in ("curved", "both"), opt["mode"] in ("iron", "both")
    skins = int(opt["skins"]) if curved else 0

    shallow = clean(grid, S.ok & (S.tan <= math.tan(math.radians(opt["max_angle"]))),
                    opt["min_area"])
    # Keep only spots where the head clears the finished part.
    depth = (skins - 1) * lh if curved else 0
    cone, head = head_height(grid, S.M, opt)
    Hz = np.nan_to_num(S.H, nan=-1)
    # Steps next to the nozzle tip are soft and only this high. Real walls are higher.
    touch = lh / 2 + opt["tip_radius"] * math.tan(math.radians(opt["max_angle"])) + 0.1
    patch = clean(grid, shallow & (Hz + touch >= cone) & (Hz - depth >= head),
                  opt["min_area"])
    c2 = grid.c ** 2
    log(f"Shallow curved top: {shallow.sum() * c2:.0f} mm2. "
        f"Safe for the head: {patch.sum() * c2:.0f} mm2.")
    if not patch.any():
        log("Nothing to do. File left alone.")
        return None

    repl, kept, line_w = {}, P.ext, 0.42
    H = np.where(patch, S.H, S.M)
    if curved:
        dist = inside_distance(grid, patch)
        ring = opt["tip_radius"] + lh / opt["cone_clear"]   # tip and cone fit inside
        while True:
            if skins < 1:
                raise Refuse("Not enough solid layers under the curved top. "
                             "Raise 'Top shell layers' to 6 or more, or use iron mode.")
            nj = np.where(patch, np.clip(1 + np.floor(dist / ring), 1, skins), 0)
            cut_z = np.where(patch, S.H - nj * lh + 0.35 * lh, np.inf)
            repl, kept = cut_extrusions(P, grid, cut_z)
            R = solid_top(P, grid, kept)
            base = S.H - (nj - 1) * lh                      # height of first skin
            bad = patch & (base - R > 1.75 * lh)
            share = bad.sum() / patch.sum()
            log(f"{skins} curved layers: {share * 100:.1f}% without solid support below.")
            if share <= 0.03:
                break
            skins -= 1

    # Safe travel height over everything, including the new skin.
    Mfin = np.where(patch, np.maximum(S.M, np.nan_to_num(S.H) + lh), S.M)
    safe = np.maximum(*head_height(grid, Mfin, opt))
    wr = Writer(P, grid, safe, float(max(Mfin.max(), P.ztop[-1])), opt)
    wr.add(MARK + " mode=" + opt["mode"])
    wr.add("M204 S2000")
    Hfill = grow(grid, H, patch)
    if curved:
        for j in range(skins, 0, -1):
            reg = patch & (nj >= j)
            zmap = Hfill - (j - 1) * lh
            # Near plastic that was not cut, ride a little higher.
            wall = np.where(reg, 0.0, np.where(patch, R, S.M))
            zmap = grow(grid, np.maximum(zmap, cone_height(grid, wall, opt) - 0.15), reg)
            gap = np.where(nj == j, base - R, lh)
            gap = grow(grid, np.clip(gap, 0.05, 1.75 * lh), reg)
            wr.add(f"; nonplanar skin {skins - j + 1}/{skins}")
            wr.add("; FEATURE: Top surface")
            wr.add(f"; LINE_WIDTH: {line_w}")
            wr.add(f"; LAYER_HEIGHT: {lh:g}")
            d = inside_distance(grid, reg)
            for ch in contours(grid, d, line_w / 2):
                wr.chain(ch, zmap, gap, line_w, opt["skin_speed"])
            for ch in raster(grid, d > line_w * 1.4, line_w, math.radians(45 if j % 2 else 135)):
                wr.chain(ch, zmap, gap, line_w, opt["skin_speed"])
    if iron:
        if curved:
            surf, gap = Hfill, np.zeros(grid.shape)
        else:                        # fill the steps up to their outer corners
            surf = Hfill + lh / 2
            gap = np.where(patch, surf - S.M, 0.0)
        zmap = tip_height(grid, np.where(patch, surf, S.M), opt)
        reg = clean(grid, patch & (zmap - surf <= 0.3), opt["min_area"] / 2)
        zmap = ndi.gaussian_filter(grow(grid, zmap, reg), 0.2 / grid.c)
        gap = np.clip(gap, 0, lh) + opt["iron_flow"]
        wr.add("; nonplanar ironing")
        wr.add("; FEATURE: Ironing")
        wr.add(f"; LINE_WIDTH: {opt['iron_spacing']:g}")
        wr.add(f"; LAYER_HEIGHT: {lh:g}")
        for ch in raster(grid, inside_distance(grid, reg) > 0.2, opt["iron_spacing"],
                         math.radians(0 if curved else 45)):
            wr.chain(ch, zmap, gap, opt["iron_spacing"], opt["iron_speed"])
    if wr.pos is None:
        log("No usable paths. File left alone.")
        return None
    wr.pull()
    wr.add(f"G1 Z{wr.top + 1.0:.3f} F1200")
    wr.add("; NONPLANAR_END")
    log(f"Added {wr.volume / 1000:.2f} cm3 of moves, about {wr.seconds / 60:.0f} min extra. "
        "Bambu Studio's time estimate does not include this.")
    return rewrite(P, repl, wr.retract, wr.out)


def grow(grid, a, mask):
    """Extend values from mask outward, so sampling at the edge stays smooth."""
    if not mask.any():
        return a
    i = ndi.distance_transform_edt(~mask, return_distances=False, return_indices=True)
    return a[i[0], i[1]]


# ------------------------------------------------------------ files, window, CLI

def read_lines(data):
    return data.decode("utf-8", "surrogateescape").splitlines(keepends=True)


def run_file(path, opt, log):
    path = Path(path)
    if path.suffix.lower() != ".3mf":
        # newline handling: work on bytes so the file keeps its own line ends
        new = process(read_lines(path.read_bytes()), opt, log)
        if new is None:
            return False
        tmp = path.with_name(path.name + ".nonplanar")
        tmp.write_bytes("".join(new).encode("utf-8", "surrogateescape"))
        os.replace(tmp, path)
        return True
    changed = {}
    with zipfile.ZipFile(path) as z:
        plates = [n for n in z.namelist() if re.fullmatch(r"Metadata/plate_\d+\.gcode", n)]
        if not plates:
            raise Refuse("No sliced plate in this 3mf. Export 'plate sliced file' first.")
        for n in plates:
            log(n)
            new = process(read_lines(z.read(n)), opt, log)
            if new is not None:
                data = "".join(new).encode("utf-8", "surrogateescape")
                changed[n] = data
                changed[n + ".md5"] = hashlib.md5(data).hexdigest().upper().encode()
        if not changed:
            return False
        tmp = path.with_name(path.name + ".tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as o:
            for item in z.infolist():
                o.writestr(item, changed.get(item.filename, z.read(item.filename)))
    os.replace(tmp, path)
    return True


def ask(opt):
    """Small window. Returns the chosen options."""
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Non-planar " + VERSION)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    f = ttk.Frame(root, padding=16)
    f.grid()
    mode = tk.StringVar(value=opt["mode"])
    ttk.Label(f, text="Top surface for this print").grid(sticky="w", columnspan=2)
    for key, text in (("off", "Normal (no change)"), ("iron", "Non-planar ironing"),
                      ("curved", "Curved top layers"), ("both", "Curved layers + ironing")):
        ttk.Radiobutton(f, text=text, value=key, variable=mode).grid(sticky="w", columnspan=2)
    ang, sk = tk.StringVar(value=f"{opt['max_angle']:g}"), tk.StringVar(value=str(opt["skins"]))
    ttk.Label(f, text="Steepest angle (deg)").grid(row=6, column=0, sticky="w", pady=(10, 0))
    ttk.Spinbox(f, from_=3, to=20, textvariable=ang, width=6).grid(row=6, column=1, pady=(10, 0))
    ttk.Label(f, text="Curved layers").grid(row=7, column=0, sticky="w")
    ttk.Spinbox(f, from_=1, to=5, textvariable=sk, width=6).grid(row=7, column=1)
    result = dict(opt, mode="off")       # closing the window means no change

    def done(*_):
        try:
            result.update(mode=mode.get(), max_angle=min(20.0, max(3.0, float(ang.get()))),
                          skins=min(5, max(1, int(sk.get()))))
        except ValueError:
            return
        root.destroy()
    ttk.Button(f, text="OK", command=done).grid(row=8, column=0, columnspan=2, pady=(12, 0))
    root.bind("<Return>", done)
    root.mainloop()
    return result


def windows_setup(folder="C:\\nonplanar"):
    """Copy the tool to a short path and make a .bat that starts it.

    Bambu Studio on Windows needs a full path to a real file. A plain "python",
    or Python from the Microsoft Store, can fail that check. A .bat passes it.
    """
    folder = Path(folder)
    try:
        folder.mkdir(exist_ok=True)
        script, bat = folder / "nonplanar.py", folder / "nonplanar.bat"
        if Path(__file__).resolve() != script.resolve():
            shutil.copyfile(__file__, script)
        bat.write_bytes(("@echo off\r\nchcp 65001 >nul\r\n"
                         f'"{sys.executable}" "{script}" %*\r\n').encode("utf-8"))
    except OSError as e:
        raise Refuse(f"Cannot write to {folder}: {e}")
    return str(bat)


def setup():
    import_libs()
    print("Python packages: OK\n")
    line = windows_setup() if os.name == "nt" else \
        f'"{sys.executable}" "{Path(__file__).resolve()}"'
    print("Paste this one line in Bambu Studio > Process > Others > Post-processing scripts.")
    print("Delete anything already in that box first.\n")
    print("    " + line + "\n")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Non-planar post-processor for Bambu Studio (A1, 0.4)")
    ap.add_argument("file", nargs="?", help=".gcode or .gcode.3mf, changed in place")
    ap.add_argument("--mode", choices=["ask", "off", "iron", "curved", "both"], default="ask")
    ap.add_argument("--setup", action="store_true", help="show the line to paste in Bambu Studio")
    ap.add_argument("--output", help="write here instead of changing the file")
    for k, v in DEFAULTS.items():
        if k != "mode":
            ap.add_argument("--" + k.replace("_", "-"), type=type(v))
    a = ap.parse_args(argv)
    if a.setup:
        try:
            return setup()
        except Refuse as e:
            print("Setup stopped: " + str(e), file=sys.stderr)
            return 1
    if not a.file:
        ap.error("file is missing")
    HOME.mkdir(exist_ok=True)
    logfile = HOME / "last-run.txt"
    notes = [time.strftime("%Y-%m-%d %H:%M:%S ") + VERSION]

    def log(s):
        notes.append(s)
        print(s)
    saved = HOME / "settings.json"
    code = 0
    try:
        opt = dict(DEFAULTS)
        if saved.exists():
            opt.update({k: v for k, v in json.loads(saved.read_text()).items() if k in DEFAULTS})
        opt.update({k: v for k in DEFAULTS if k != "mode" and (v := getattr(a, k)) is not None})
        if a.mode == "ask":
            opt = ask(opt)
            if opt["mode"] != "off":
                saved.write_text(json.dumps(opt, indent=1))
        else:
            opt["mode"] = a.mode
        log("Mode: " + opt["mode"])
        target = a.file
        if a.output:
            shutil.copyfile(a.file, a.output)
            target = a.output
        if opt["mode"] != "off":
            import_libs()
            log("Changed." if run_file(target, opt, log) else "Not changed.")
    except Refuse as e:
        notes.append("STOPPED: " + str(e))
        print("Non-planar: " + str(e), file=sys.stderr)
        code = 1
    except Exception as e:
        import traceback
        notes.append(traceback.format_exc())
        print(f"Non-planar: {type(e).__name__}: {e}. Details: {logfile}", file=sys.stderr)
        code = 1
    logfile.write_text("\n".join(notes) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
