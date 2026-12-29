#!/usr/bin/env python3
"""Non-planar post-processor for Bambu Studio (Bambu Lab A1, 0.4 mm nozzle). V01

Bambu Studio runs this right after slicing (Process > Others > Post-processing
scripts), so "Print plate" sends the changed file.

Modes
  iron    after the print, follow shallow curved tops, fill the steps, iron them
  curved  replace the top skin of shallow curved tops with real curved layers
  both    curved, then iron
  off     leave the file alone
  ask     show a window with a preview on every slice (default)

The surface is rebuilt from the outer walls in the G-code. No STL is needed.
"""
import argparse, base64, gc, hashlib, io, json, math, os, queue, re, shutil, sys, threading
import time, zipfile
from pathlib import Path

VERSION = "V01.4"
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

# Highest values the window accepts.
# Angle: at 30 deg the nozzle edge dug in more than 0.35 mm in simulation.
# Head gap: just under nozzle_height (4.76) in Bambu's own A1 profile.
MAX = dict(max_angle=25.0, skins=10, head_clear=4.7)
MIN = dict(max_angle=3.0, skins=1, head_clear=1.0)

MODEL = {"Inner wall", "Outer wall", "Overhang wall", "Sparse infill", "Top surface",
         "Bottom surface", "Internal solid infill", "Floating vertical shell",
         "Gap infill", "Bridge", "Internal Bridge", "Ironing"}
IGNORE = {"Custom", "Flush", "Undefined"}
NORMAL, UNDER, CURVED, IRONED = 0, 1, 2, 3       # kinds of moves in the preview


class Refuse(Exception):
    """The file cannot be processed safely."""


class AlreadyDone(Refuse):
    """This tool has already changed the file."""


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
        # Rough spots in the wall lines leave pinholes. Bridge them from around,
        # but only where the plastic really is at that height (not a screw hole).
        fill = small_holes(grid, ok) & (T >= 0)
        if fill.any():
            guess = self.smooth(H, ok, 0.6, everywhere=True)
            fill &= np.abs(self.M - guess) < 1.5 * float(np.median(lh))
            H = np.where(fill, guess, H)
            ok |= fill
        self.H = self.smooth(H, ok, 0.35)
        self.guide = self.smooth(H, ok, 0.8, everywhere=True)   # for path directions
        good = ok & np.isfinite(tan)
        self.tan = np.where(ok, self.smooth(np.minimum(tan, 1.0), good, 0.6, everywhere=True),
                            np.inf)
        self.ok = ok

    def smooth(self, a, mask, sigma_mm, everywhere=False):
        s = sigma_mm / self.grid.c
        num = ndi.gaussian_filter(np.where(mask, a, 0.0), s)
        den = ndi.gaussian_filter(mask.astype(float), s)
        return np.where(mask | everywhere, num / np.maximum(den, 1e-6), np.nan)


def small_holes(grid, mask, area=3.0):
    """Holes in mask that are smaller than area (mm2)."""
    lab, n = ndi.label(~mask)
    size = np.bincount(lab.ravel(), minlength=n + 1) * grid.c ** 2
    size[0] = np.inf
    return size[lab] < area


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

    # A cone is the flat tip widened again and again by a small cone. Each pass adds
    # 3 cells. Paths made of short steps are up to 3% too long, hence 0.97.
    out = tip_height(grid, M, opt)
    d = disc(3)
    for _ in range(math.ceil((knee - tip) / (3 * grid.c))):
        out = ndi.grey_dilation(out, footprint=d <= 3, mode="nearest",
                                structure=-d * grid.c * cone * 0.97)
    return (out,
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


def follow(grid, field, reg, spacing, first=()):
    """Paths along lines of equal height, so along the layer boundaries.

    Lines are taken from a fine stack of heights. A piece is kept when it is about
    one spacing away from the lines already kept. Returns (pieces, closed flags)."""
    if not reg.any():
        return []
    jj, ii = np.nonzero(reg)
    j0, j1 = max(jj.min() - 3, 0), jj.max() + 4
    i0, i1 = max(ii.min() - 3, 0), ii.max() + 4
    f = 2 if max(j1 - j0, i1 - i0) > 900 else 1
    part = field[j0:j1:f, i0:i1:f]
    inside = reg[j0:j1:f, i0:i1:f]
    # Choose heights so that the lines are evenly spaced on average.
    gy, gx = np.gradient(part, grid.c * f)
    z, slope = part[inside], np.hypot(gx, gy)[inside]
    if z.max() - z.min() < 1e-6:
        return []
    edges = np.linspace(z.min(), z.max(), 401)
    count = np.histogram(z, edges)[0]
    rise = np.histogram(z, edges, weights=slope)[0]
    way = np.r_[0, np.cumsum(np.diff(edges) * count / np.maximum(rise, 1e-9))]
    levels = np.interp(np.arange(spacing / 4, way[-1], spacing / 4), way, edges)
    gen = contourpy.contour_generator(z=part)

    # Map of what is already covered, finer than the spacing.
    size = max(j1 - j0, i1 - i0) * grid.c
    cell = max(spacing / 6, size / 8000)
    ox, oy = grid.x0 + i0 * grid.c - 1, grid.y0 + j0 * grid.c - 1
    shape = (int(((j1 - j0) * grid.c + 2) / cell) + 1, int(((i1 - i0) * grid.c + 2) / cell) + 1)
    kept = []

    def index(p):
        return (np.clip(((p[:, 1] - oy) / cell).astype(int), 0, shape[0] - 1),
                np.clip(((p[:, 0] - ox) / cell).astype(int), 0, shape[1] - 1))

    def stamper(radius):
        mask = np.zeros(shape, bool)
        d = disc(radius / cell + 1)
        dy, dx = np.nonzero(d <= radius / cell)
        r = d.shape[0] // 2

        def stamp(p):
            a, b = index(p)
            mask[np.clip(a[:, None] + dy - r, 0, shape[0] - 1),
                 np.clip(b[:, None] + dx - r, 0, shape[1] - 1)] = True
        return mask, stamp
    fixed = [even(np.asarray(p), spacing / 3) for p in first]
    shortest = max(3 * spacing, 0.8)
    for want, least in ((0.98, 0.65), (0.7, 0.5)):       # second pass fills leftovers
        far, stamp_far = stamper(want * spacing)
        near, stamp_near = stamper(least * spacing)
        for p in fixed + [k[0] for k in kept]:
            stamp_far(p); stamp_near(p)
        for level in levels:
            for line in gen.lines(level):
                if len(line) < 3:
                    continue
                closed = bool(np.allclose(line[0], line[-1]))
                p = np.c_[grid.x0 + (i0 + line[:, 0] * f + 0.5) * grid.c,
                          grid.y0 + (j0 + line[:, 1] * f + 0.5) * grid.c]
                p = even(p, spacing / 3)
                a, b = index(p)
                inreg = grid.sample(reg.astype(np.uint8), p[:, 0], p[:, 1], 0) > 0
                free, core = inreg & ~near[a, b], ~far[a, b]
                if free.all():
                    runs = [(p, core, closed)]
                else:
                    if closed:                           # start the loop at a blocked spot
                        k = int(np.argmin(free))
                        p, free, core = (np.r_[v[k:-1], v[:k + 1]] for v in (p, free, core))
                    e = np.flatnonzero(np.diff(np.r_[0, free.astype(np.int8), 0]))
                    runs = [(p[x:y], core[x:y], False) for x, y in zip(e[::2], e[1::2])]
                for q, c, loop in runs:
                    if len(q) * spacing / 3 >= shortest and c.any():
                        kept.append((q, loop))
                        stamp_far(q); stamp_near(q)
    return kept


def even(p, step):
    """The same line with points at an even distance."""
    seg = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    n = max(1, math.ceil(seg[-1] / step))
    s = np.linspace(0, seg[-1], n + 1)
    return np.c_[np.interp(s, seg, p[:, 0]), np.interp(s, seg, p[:, 1])]


def link(pieces, field, grid, spacing):
    """Order pieces from low to high and join neighbours without lifting."""
    if not pieces:
        return []
    lines = [even(p, min(0.5, max(0.1, len(p) * spacing / 3 / 16))) for p, _ in pieces]
    loop = [c for _, c in pieces]
    spots, owner = [], []
    for n, p in enumerate(lines):
        ends = p[:-1] if loop[n] else p[[0, -1]]         # a loop can start anywhere
        spots.append(ends); owner.append(np.full(len(ends), n))
    spots, owner = np.vstack(spots), np.concatenate(owner)
    height = grid.sample(np.nan_to_num(field), spots[:, 0], spots[:, 1])
    left = np.ones(len(spots), bool)
    chains, pos = [], None
    while left.any():
        idx = np.flatnonzero(left)
        if pos is None:
            i = idx[np.argmin(height[idx])]
        else:
            i = idx[np.argmin(((spots[idx] - pos) ** 2).sum(1))]
        n = owner[i]
        p = lines[n]
        if loop[n]:
            k = int(np.argmin(((p[:-1] - spots[i]) ** 2).sum(1)))
            k = (k + 2) % (len(p) - 1)                   # let the seam wander
            p = np.r_[p[k:-1], p[:k + 1]]
        elif np.abs(p[-1] - spots[i]).sum() < np.abs(p[0] - spots[i]).sum():
            p = p[::-1]
        if pos is not None and math.dist(pos, p[0]) < max(1.2, 2.5 * spacing):
            chains[-1].append(p)
        else:
            chains.append([p])
        pos = p[-1]
        left[owner == n] = False
    return chains


def local_widths(grid, reg, chains, gap, spacing):
    """Line width at every point: the area that is closest to it."""
    pts = np.vstack([p for ch in chains for p in ch])
    i, j = (np.clip(np.rint(v).astype(int), 0, m - 1)
            for v, m in zip(grid.ij(pts[:, 0], pts[:, 1]), (grid.w, grid.h)))
    ids = np.full(grid.shape, -1)
    dense = [(even(np.array([a, b]), grid.c), n) for n, (a, b) in enumerate(zip(pts[:-1], pts[1:]))
             if math.dist(a, b) < 0.6]
    for q, n in dense:
        x, y = grid.ij(q[:, 0], q[:, 1])
        half = len(q) // 2
        x, y = np.rint(x).astype(int), np.rint(y).astype(int)
        ids[y[:half + 1], x[:half + 1]] = n
        ids[y[half:], x[half:]] = n + 1
    ids[j, i] = np.arange(len(pts))
    d, near = ndi.distance_transform_edt(ids < 0, return_indices=True)
    use = reg & (d * grid.c <= spacing)
    area = np.bincount(ids[near[0][use], near[1][use]], minlength=len(pts)) * grid.c ** 2
    out, n = [], 0
    for ch in chains:
        row = []
        for p in ch:
            a = area[n:n + len(p)]
            n += len(p)
            seg = np.hypot(*np.diff(p, axis=0).T)
            own = np.r_[seg, 0] / 2 + np.r_[0, seg] / 2
            k = min(9, len(p) // 2 * 2 - 1)
            box = np.ones(max(k, 1))
            w = np.convolve(a, box, "same") / np.maximum(np.convolve(own, box, "same"), 1e-6)
            w = np.clip(w, 0.6 * spacing, 1.5 * spacing)
            row.append((w[1:] + w[:-1]) / 2)
        out.append(row)
    return out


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
        self.kind, self.shown = CURVED, []       # for the preview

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

    def chain(self, chain, zmap, gapmap, spacing, speed, widths=None):
        first = True
        for n, pts in enumerate(chain):
            z = self.g.sample(zmap, pts[:, 0], pts[:, 1])
            self.shown.append((pts, z, spacing, self.kind))
            mid = (pts[1:] + pts[:-1]) / 2
            gap = np.maximum(self.g.sample(gapmap, mid[:, 0], mid[:, 1]), 0)
            if first:
                self.travel((*pts[0], z[0]))
                first = False
            else:                    # short hop to the next zigzag line
                self.add(f"G1 X{pts[0, 0]:.3f} Y{pts[0, 1]:.3f} Z{z[0]:.3f} F{speed * 60:.0f}")
            length = np.hypot(*np.diff(pts, axis=0).T)
            vol = gap * (widths[n] if widths else spacing) * length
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


def prepare(lines, opt):
    """The part that is the same for every mode: read the file, find the surface."""
    if any(l.startswith("; NONPLANAR_") for l in lines):
        raise AlreadyDone("File was already processed. Left alone.")
    P = Parsed(lines)
    model, nozzle = P.cfg.get("printer_model", "?"), P.num("nozzle_diameter", 0)
    if model != "Bambu Lab A1" or abs(nozzle - 0.4) > 1e-6:
        raise Refuse(f"Made for Bambu Lab A1 with 0.4 nozzle. This file: {model}, {nozzle:g} mm.")
    ext = [e for e in P.ext if e[2] not in IGNORE]
    if not ext:
        raise Refuse("No printed moves found.")
    grid = Grid(ext)
    return P, grid, Surface(grid, P, opt)


def process(lines, opt, log, prep=None, info=None):
    """Return new lines, or None when there is nothing to do.

    info, if given, receives what the preview needs."""
    info = {} if info is None else info
    try:
        P, grid, S = prep or prepare(lines, opt)
    except AlreadyDone as e:
        log(str(e))
        return None
    lh = float(np.median(P.height[1:])) if len(P.height) > 1 else P.height[0]
    curved, iron = opt["mode"] in ("curved", "both"), opt["mode"] in ("iron", "both")
    skins = int(opt["skins"]) if curved else 0

    shallow = S.ok & (S.tan <= math.tan(math.radians(opt["max_angle"])))
    shallow = clean(grid, shallow | (small_holes(grid, shallow) & S.ok), opt["min_area"])
    # Keep only spots where the head clears the finished part.
    depth = (skins - 1) * lh if curved else 0
    cone, head = head_height(grid, S.M, opt)
    Hz = np.nan_to_num(S.H, nan=-1)
    # Steps next to the nozzle tip are soft and only this high. Real walls are higher.
    touch = lh / 2 + opt["tip_radius"] * np.where(shallow, S.tan, 0) + 0.1
    patch = clean(grid, shallow & (Hz + touch >= cone) & (Hz - depth >= head),
                  opt["min_area"])
    c2 = grid.c ** 2
    log(f"Shallow curved top: {shallow.sum() * c2:.0f} mm2. "
        f"Safe for the head: {patch.sum() * c2:.0f} mm2.")
    info.update(low=shallow & ~patch, steep=S.ok & ~shallow, c2=c2)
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
        if skins < int(opt["skins"]):
            # Fewer layers reach less deep, so the head may clear a bigger area.
            return process(lines, dict(opt, skins=skins), log, (P, grid, S), info)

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
            wr.kind = CURVED if j == 1 else UNDER
            zmap = Hfill - (j - 1) * lh
            # Near plastic that was not cut, ride a little higher.
            wall = np.where(reg, 0.0, np.where(patch, R, S.M))
            zmap = np.maximum(zmap, cone_height(grid, wall, opt) - 0.15)
            # On steep spots the uphill side of the tip must not dig in too far.
            own = np.where(reg, zmap, 0.0)
            zmap = grow(grid, np.maximum(zmap, tip_height(grid, own, opt) - 0.2), reg)
            gap = np.where(nj == j, base - R, lh)
            gap = grow(grid, np.clip(gap, 0.05, 1.75 * lh), reg)
            wr.add(f"; nonplanar skin {skins - j + 1}/{skins}")
            wr.add("; FEATURE: Top surface")
            wr.add(f"; LINE_WIDTH: {line_w}")
            wr.add(f"; LAYER_HEIGHT: {lh:g}")
            d = inside_distance(grid, reg)
            border = contours(grid, d, line_w / 2)
            for ch in border:
                wr.chain(ch, zmap, gap, line_w, opt["skin_speed"])
            if j == 1:                   # the one you see: along the layer boundaries
                area = d > line_w
                chains = link(follow(grid, S.guide, area, line_w, [p for ch in border for p in ch]),
                              S.guide, grid, line_w)
                if chains:
                    for ch, w in zip(chains, local_widths(grid, area, chains, gap, line_w)):
                        wr.chain(ch, zmap, gap, line_w, opt["skin_speed"], w)
                continue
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
        wr.kind = IRONED
        wr.add("; nonplanar ironing")
        wr.add("; FEATURE: Ironing")
        wr.add(f"; LINE_WIDTH: {opt['iron_spacing']:g}")
        wr.add(f"; LAYER_HEIGHT: {lh:g}")
        paths = follow(grid, S.guide, inside_distance(grid, reg) > 0.2, opt["iron_spacing"])
        for ch in link(paths, S.guide, grid, opt["iron_spacing"]):
            wr.chain(ch, zmap, gap, opt["iron_spacing"], opt["iron_speed"])
    if wr.pos is None:
        log("No usable paths. File left alone.")
        return None
    wr.pull()
    wr.add(f"G1 Z{wr.top + 1.0:.3f} F1200")
    wr.add("; NONPLANAR_END")
    log(f"Added {wr.volume / 1000:.2f} cm3 of moves, about {wr.seconds / 60:.0f} min extra. "
        "Bambu Studio's time estimate does not include this.")
    info.update(kept=kept, extra=wr.shown, area=patch.sum() * c2, minutes=wr.seconds / 60,
                skins=skins)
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


def run_file(path, opt, log, planner=None):
    path = Path(path)
    if path.suffix.lower() != ".3mf":
        # newline handling: work on bytes so the file keeps its own line ends
        new = planner.result(opt, log) if planner else \
            process(read_lines(path.read_bytes()), opt, log)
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


class Planner:
    """Works out each choice once, for the preview and for the final file."""

    def __init__(self, path):
        self.path, self.lock = Path(path), threading.Lock()
        self.lines = self.prep = self.error = None
        self.cache = {}

    @staticmethod
    def key(opt):
        m = opt["mode"]
        if m == "off":
            return (m,)
        return (m, opt["max_angle"], opt["head_clear"],
                opt["skins"] if m in ("curved", "both") else 0)

    def load(self, opt):
        import_libs()
        if self.path.suffix.lower() == ".3mf":        # preview shows the first plate
            with zipfile.ZipFile(self.path) as z:
                names = sorted(n for n in z.namelist()
                               if re.fullmatch(r"Metadata/plate_\d+\.gcode", n))
                if not names:
                    raise Refuse("No sliced plate in this 3mf.")
                self.lines = read_lines(z.read(names[0]))
        else:
            self.lines = read_lines(self.path.read_bytes())
        self.prep = prepare(self.lines, opt)

    def plan(self, opt):
        """Returns dict(new, notes, info, error)."""
        with self.lock:
            k = self.key(opt)
            if k in self.cache:
                return self.cache[k]
            r = dict(new=None, notes=[], info={}, error=None)
            try:
                if self.error:
                    raise self.error
                if self.prep is None:
                    try:
                        self.load(opt)
                    except Refuse as e:
                        self.error = e
                        raise
                if opt["mode"] != "off":
                    r["new"] = process(self.lines, opt, r["notes"].append, self.prep, r["info"])
                r["seg"] = segments(self.prep[0], r["info"])
            except Refuse as e:
                r["error"] = e
            self.cache[k] = r
            return r

    def result(self, opt, log):
        r = self.plan(opt)
        for n in r["notes"]:
            log(n)
        if isinstance(r["error"], AlreadyDone):
            log(str(r["error"]))
        elif r["error"]:
            raise r["error"]
        return r["new"]


# ------------------------------------------------------------ preview pictures

COLORS = {NORMAL: ("#b9c0c7", "#838c95"), CURVED: ("#4c8bf5", "#1f5fc4"),
          UNDER: ("#4c8bf5", "#1f5fc4"),
          IRONED: ("#d9480f", "#d9480f")}
LOW, STEEP = "#c2255c", "#f2c037"                # why a curved area is left out
TOP_SIZE, SIDE_SIZE = (640, 300), (640, 250)
MARGIN = 38                                      # left of the side view, for heights


def segments(P, info):
    """All printed lines as rows: x0 y0 z0 x1 y1 z1 width height kind."""
    out = []
    for _, layer, feat, width, pts, _ in info.get("kept", P.ext):
        if feat in IGNORE:
            continue
        z, h = P.ztop[layer], P.height[layer]
        out.extend((*a, z, *b, z, width, h, NORMAL) for a, b in zip(pts[:-1], pts[1:]))
    rows = [np.array(out, float).reshape(-1, 9)]
    lh = float(np.median(P.height))
    for pts, z, width, kind in info.get("extra", ()):
        n = len(pts) - 1
        rows.append(np.c_[pts[:-1], z[:-1], pts[1:], z[1:],
                          np.full(n, width), np.full(n, lh), np.full(n, kind)])
    return np.vstack(rows)


class View:
    """Where the part is cut, and how much of it is shown. Never stretched."""

    def __init__(self, prep, max_angle):
        P, g, S = prep
        self.grid, self.T, self.M = g, S.T, S.M
        W, H = TOP_SIZE
        self.wide, self.deep = g.w * g.c, g.h * g.c
        self.scale = min(W / self.wide, H / self.deep)              # px per mm, top view
        self.left = (W - self.wide * self.scale) / 2
        self.under = (H - self.deep * self.scale) / 2
        self.ztop = float(max(P.ztop[-1], S.M.max()))
        good = S.ok & (S.tan <= math.tan(math.radians(max_angle)))
        row = int(good.sum(1).argmax()) if good.any() else g.h // 2
        self.x, self.y = g.x0 + self.wide / 2, g.y0 + (row + 0.5) * g.c
        self.zoom = 1.0
        self.focus()

    def focus(self):
        """Look at the surface at the chosen spot."""
        self.z = float(self.grid.sample(self.M, [self.x], [self.y], 0)[0])

    def to_px(self, x, y):
        g = self.grid
        return (self.left + (x - g.x0) * self.scale,
                TOP_SIZE[1] - self.under - (y - g.y0) * self.scale)

    def move_to(self, px, py):
        """Click in the top view."""
        g = self.grid
        x = g.x0 + (px - self.left) / self.scale
        y = g.y0 + (TOP_SIZE[1] - self.under - py) / self.scale
        self.x = min(max(x, g.x0), g.x0 + self.wide)
        self.y = min(max(y, g.y0), g.y0 + self.deep)
        self.focus()

    def side(self):
        """Side view: left x, lowest z, px per mm (the same both ways)."""
        W, H = SIDE_SIZE[0] - MARGIN, SIDE_SIZE[1]
        tall = self.ztop + 1.0                                      # a little air
        scale = min(W / self.wide, H / tall) * self.zoom

        def start(size, room, centre, first):
            if size <= room:                                        # all fits: centre it
                return first - (room - size) / 2
            return min(max(centre - room / 2, first), first + size - room)
        return (start(self.wide, W / scale, self.x, self.grid.x0),
                start(tall, H / scale, self.z, -0.5), scale)

    def side_move(self, px, py):
        """Click in the side view."""
        x, z, scale = self.side()
        g = self.grid
        self.x = min(max(x + (px - MARGIN) / scale, g.x0), g.x0 + self.wide)
        self.z = z + (SIDE_SIZE[1] - py) / scale


def top_image(view, seg, info):
    """From above. Grey shades are layers, colour is the changed area."""
    q, g = 2, view.grid
    im = Image.new("RGB", (TOP_SIZE[0] * q, TOP_SIZE[1] * q), "white")
    t = view.T[::-1]
    shade = np.where(t < 0, 255, 150 + 70 * t / max(1, t.max()) + 18 * (t % 2)).astype(np.uint8)
    size = [max(1, round(n * g.c * view.scale * q)) for n in (g.w, g.h)]
    rgb = np.repeat(shade[..., None], 3, 2)
    for name, color in (("low", LOW), ("steep", STEEP)):
        if name in info:
            spot = info[name][::-1]
            tint = np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)])
            rgb[spot] = (0.35 * rgb[spot] + 0.65 * tint).astype(np.uint8)
    im.paste(Image.fromarray(rgb).resize(size, Image.BILINEAR),
             (round(view.left * q), round(view.under * q)))
    d = ImageDraw.Draw(im)
    kind = int(seg[:, 8].max())                  # only the last pass, the one you see
    if kind != NORMAL:
        s = seg[seg[:, 8] == kind]
        a = np.stack(view.to_px(s[:, 0], s[:, 1]), 1) * q
        b = np.stack(view.to_px(s[:, 3], s[:, 4]), 1) * q
        for (x0, y0), (x1, y1) in zip(a.tolist(), b.tolist()):
            d.line((x0, y0, x1, y1), fill=COLORS[kind][0], width=1)
    lo, _, scale = view.side()
    hi = lo + (SIDE_SIZE[0] - MARGIN) / scale
    x0, y = view.to_px(lo, view.y)
    x1, _ = view.to_px(hi, view.y)
    d.line((0, y * q, im.width, y * q), fill="#444444", width=1)
    d.line((x0 * q, y * q, x1 * q, y * q), fill="#111111", width=5)
    return im.resize(TOP_SIZE, Image.LANCZOS)


def side_image(view, seg):
    """Cut through the part along the black line, in true proportions."""
    q = 2
    W, H = SIDE_SIZE[0] * q, SIDE_SIZE[1] * q
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    lo, zlow, scale = view.side()
    m, scale = MARGIN * q, scale * q
    hi, zhi = lo + (W - m) / scale, zlow + H / scale

    def px(x, z):
        return m + (x - lo) * scale, H - (z - zlow) * scale
    d.line((m, px(0, 0)[1], W, px(0, 0)[1]), fill="#444444", width=1)       # the plate
    x0, y0, z0, x1, y1, z1, w, h, kind = seg.T
    near = (np.minimum(y0, y1) - w / 2 < view.y) & (np.maximum(y0, y1) + w / 2 > view.y) & \
        (np.maximum(x0, x1) + w > lo) & (np.minimum(x0, x1) - w < hi) & \
        (np.maximum(z0, z1) > zlow) & (np.minimum(z0, z1) - h < zhi)
    x0, y0, z0, x1, y1, z1, w, h, kind = seg[near].T
    dx, dy = x1 - x0, y1 - y0
    length = np.maximum(np.hypot(dx, dy), 1e-9)
    steep = np.maximum(np.abs(dy) / length, 1e-6)
    t = np.clip((view.y - y0) / np.where(np.abs(dy) < 1e-9, 1e-9, dy), 0, 1)
    mid, half = x0 + dx * t, w / 2 / steep
    a = np.maximum(mid - half, np.minimum(x0, x1) - w / 2)
    b = np.minimum(mid + half, np.maximum(x0, x1) + w / 2)

    def height(x):
        u = np.where(np.abs(dx) < 1e-6, t, (x - x0) / np.where(np.abs(dx) < 1e-6, 1, dx))
        return z0 + (z1 - z0) * np.clip(u, 0, 1)
    za, zb = height(a), height(b)
    edges = scale * 0.2 > 7                       # outlines only when there is room
    order = np.argsort(kind * 1000 + np.maximum(za, zb), kind="stable")
    for i in order:
        if b[i] <= a[i]:
            continue
        k = int(kind[i])
        fill, edge = COLORS[k]
        p, r = px(a[i], za[i]), px(b[i], zb[i])
        if k == IRONED:
            d.line((*p, *r), fill=fill, width=max(q, min(2 * q, round(0.08 * scale))))
        else:
            t_px = h[i] * scale
            d.polygon([p, r, (r[0], r[1] + t_px), (p[0], p[1] + t_px)], fill=fill,
                      outline=edge if edges else fill)
    d.rectangle((0, 0, m - 1, H), fill="white")
    step = next(v for v in (0.2, 0.5, 1, 2, 5, 10, 20, 50, 100) if (zhi - zlow) / v <= 8)
    z = max(0, math.ceil(zlow / step)) * step
    while z < zhi:
        y = px(lo, z)[1]
        d.line((m - 5 * q, y, m, y), fill="#444444", width=q)
        if 8 * q < y < H - 8 * q:
            d.text((3 * q, y - 6 * q), f"{z:.1f}", fill="#444444", font=big_font(11 * q))
        z += step
    d.line((m, 0, m, H), fill="#444444", width=q)
    return im.resize(SIDE_SIZE, Image.LANCZOS)


def big_font(size):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size)
    except TypeError:                            # Pillow before 10.1
        return ImageFont.load_default()


# ------------------------------------------------------------ window

def ask(opt, planner):
    """Window with a preview. Returns the chosen options."""
    result = ask_window(opt, planner)
    gc.collect()          # free Tk objects here, never in another thread
    return result


def ask_window(opt, planner):
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Non-planar " + VERSION)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    f = ttk.Frame(root, padding=14)
    f.grid()
    left, right = ttk.Frame(f), ttk.Frame(f)
    left.grid(row=0, column=0, sticky="n", padx=(0, 16))
    right.grid(row=0, column=1)

    mode = tk.StringVar(value=opt["mode"])
    ttk.Label(left, text="Top surface for this print").grid(sticky="w", columnspan=2)
    for key, text in (("off", "Normal (no change)"), ("iron", "Non-planar ironing"),
                      ("curved", "Curved top layers"), ("both", "Curved layers + ironing")):
        ttk.Radiobutton(left, text=text, value=key, variable=mode).grid(sticky="w", columnspan=2)
    ang, sk = tk.StringVar(value=f"{opt['max_angle']:g}"), tk.StringVar(value=str(opt["skins"]))
    ttk.Label(left, text="Steepest angle (deg)").grid(row=6, column=0, sticky="w", pady=(10, 0))
    ttk.Spinbox(left, from_=MIN["max_angle"], to=MAX["max_angle"], textvariable=ang, width=6,
                format="%.0f").grid(row=6, column=1, pady=(10, 0))
    ttk.Label(left, text="Curved layers").grid(row=7, column=0, sticky="w")
    ttk.Spinbox(left, from_=MIN["skins"], to=MAX["skins"], textvariable=sk, width=6).grid(
        row=7, column=1)
    gap = tk.StringVar(value=f"{opt['head_clear']:g}")
    ttk.Label(left, text="Head gap (mm)").grid(row=8, column=0, sticky="w")
    ttk.Spinbox(left, from_=MIN["head_clear"], to=MAX["head_clear"], increment=0.1,
                textvariable=gap, width=6).grid(row=8, column=1)
    ttk.Label(left, text="Nozzle tip up to the lowest part around it. Measure it on your "
                         "printer. Too big a number and the head hits the print.",
              wraplength=210, justify="left", foreground="#8a4b00").grid(
        row=9, column=0, columnspan=2, sticky="w")
    status = tk.StringVar(value="Reading file...")
    ttk.Label(left, textvariable=status, wraplength=210, justify="left").grid(
        row=10, column=0, columnspan=2, sticky="nw", pady=(14, 0))
    ok_button = ttk.Button(left, text="OK")
    ok_button.grid(row=11, column=0, columnspan=2, pady=(14, 0))

    ttk.Label(right, text="From above, with the last visible pass. Click or drag to move the cut.").grid(row=0, sticky="w")
    blank = [tk.PhotoImage(width=w, height=h) for w, h in (TOP_SIZE, SIDE_SIZE)]
    top = tk.Label(right, image=blank[0], bg="white", bd=1, relief="solid")
    top.grid(row=1)
    ttk.Label(right, text="Cut through the layers, true proportions, height in mm. "
                          "Mouse wheel zooms, click to centre.").grid(
        row=2, sticky="w", pady=(8, 0))
    side = tk.Label(right, image=blank[1], bg="white", bd=1, relief="solid")
    side.grid(row=3)
    bar = ttk.Frame(right)
    bar.grid(row=4, sticky="ew", pady=(6, 0))
    for color, text in ((COLORS[NORMAL][0], "Normal"), (COLORS[CURVED][0], "Curved"),
                        (COLORS[IRONED][0], "Ironing"), (STEEP, "Too steep"),
                        (LOW, "Head would hit")):
        tk.Label(bar, bg=color, width=2).pack(side="left")
        ttk.Label(bar, text=text).pack(side="left", padx=(3, 8))
    zoom = tk.DoubleVar(value=0.0)               # 0 fits the part, 1 is 40 times
    ttk.Scale(bar, from_=0, to=1, variable=zoom, length=130,
              command=lambda *_: redraw_soon()).pack(side="right")
    ttk.Label(bar, text="Zoom").pack(side="right", padx=(0, 6))

    result = dict(opt, mode="off")       # closing the window means no change
    state = dict(view=None, plan=None, drawn=None, job=None, images=blank)
    wanted, answers, stop = queue.Queue(), queue.Queue(), threading.Event()

    def current():
        try:
            typed = dict(max_angle=float(ang.get()), skins=int(float(sk.get())),
                         head_clear=float(gap.get()))
            return dict(opt, mode=mode.get(),
                        **{k: min(MAX[k], max(MIN[k], v)) for k, v in typed.items()})
        except ValueError:
            return None                  # half-typed number

    def worker():
        while not stop.is_set():
            want = wanted.get()
            while not wanted.empty():
                want = wanted.get()      # only the newest choice matters
            if want is None:
                return
            # Then prepare the other choices, if this is a quick file.
            for m in [want["mode"]] + [m for m in ("iron", "curved", "both", "off")
                                       if m != want["mode"]]:
                if m != want["mode"] and (stop.is_set() or not wanted.empty() or slow):
                    break
                start = time.time()
                o = dict(want, mode=m)
                try:
                    plan = planner.plan(o)
                except Exception as e:   # the preview must never block the user
                    plan = dict(error=e, info={}, notes=[], new=None)
                slow = time.time() - start > 5
                answers.put((planner.key(o), plan))

    def request(*_):
        for k, var in (("max_angle", ang), ("skins", sk), ("head_clear", gap)):
            try:
                if float(var.get()) > MAX[k]:
                    var.set(f"{MAX[k]:g}")       # show the real limit
            except ValueError:
                return
        o = current()
        if o is None:
            return
        state["plan"] = None
        ok_button.state(["!disabled"])
        status.set("Working...")
        wanted.put(o)

    def poll():
        o = current()
        while not answers.empty():
            k, plan = answers.get()
            if o and k == planner.key(o) and state["plan"] is not plan:
                state["plan"] = plan
                show(plan, o)
        root.after(80, poll)

    def show(plan, o):
        info, err = plan["info"], plan["error"]
        if err:
            status.set(("Cannot do this: " if o["mode"] != "off" else "No preview: ") + str(err))
            if o["mode"] != "off" and not isinstance(err, AlreadyDone):
                ok_button.state(["disabled"])
        elif o["mode"] == "off":
            status.set("File stays as sliced.")
        elif plan["new"] is None:
            status.set("No safe curved area found. File stays as sliced." + why(info, o))
        else:
            text = f"Changed area: {info['area']:.0f} mm2\nExtra time: about {info['minutes']:.0f} min"
            if o["mode"] != "iron":
                text += f"\nCurved layers used: {info['skins']}"
                if info["skins"] < o["skins"]:
                    text += (f"\nYou asked {o['skins']}. For that, set Top shell layers in "
                             f"Bambu Studio to {o['skins'] + 3} or more.")
            status.set(text + why(info, o))
        if "seg" in plan:
            if state["view"] is None:
                state["view"] = View(planner.prep, o["max_angle"])
            redraw_soon()

    def why(info, o):
        """What keeps the changed area from growing."""
        text = ""
        steep, low = (info[k].sum() * info["c2"] if k in info else 0 for k in ("steep", "low"))
        if steep > 5:
            text += f"\n\nYellow, {steep:.0f} mm2: steeper than {o['max_angle']:g} deg."
        if low > 5:
            text += (f"\n\nRed, {low:.0f} mm2: head would hit. It is more than "
                     f"{o['head_clear']:g} mm (head gap) below a higher spot nearby. "
                     "Angle and layers cannot change this.")
        return text

    def redraw_soon():
        if state["job"] is None:
            state["job"] = root.after(30, redraw)

    def redraw():
        state["job"] = None
        view, plan = state["view"], state["plan"]
        if view is None or plan is None or "seg" not in plan:
            return
        view.zoom = 40 ** zoom.get()
        images = []
        for im in (top_image(view, plan["seg"], plan["info"]), side_image(view, plan["seg"])):
            buf = io.BytesIO()
            im.save(buf, "PNG", compress_level=1)
            images.append(tk.PhotoImage(data=base64.b64encode(buf.getvalue())))
        top.configure(image=images[0])
        side.configure(image=images[1])
        state["images"] = images         # Tk needs a live reference

    def pick(event):
        if state["view"]:
            state["view"].move_to(event.x, event.y)
            redraw_soon()

    def side_pick(event):
        if state["view"]:
            state["view"].side_move(event.x, event.y)
            redraw_soon()

    def wheel(event):
        up = event.num == 4 or event.delta > 0
        zoom.set(min(1.0, max(0.0, zoom.get() + (0.05 if up else -0.05))))
        redraw_soon()

    def done(*_):
        o = current()
        if o and not ok_button.instate(["disabled"]):
            result.update(o)
            root.destroy()
    ok_button.configure(command=done)
    root.bind("<Return>", done)
    top.bind("<Button-1>", pick)
    top.bind("<B1-Motion>", pick)
    side.bind("<Button-1>", side_pick)
    for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        side.bind(name, wheel)
        top.bind(name, wheel)
    for v in (mode, ang, sk, gap):
        v.trace_add("write", request)
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    request()
    poll()
    root.mainloop()
    stop.set()
    wanted.put(None)
    thread.join()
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
    saved, planner = HOME / "settings.json", None
    code = 0
    try:
        opt = dict(DEFAULTS)
        if saved.exists():
            opt.update({k: v for k, v in json.loads(saved.read_text()).items() if k in DEFAULTS})
        opt.update({k: v for k in DEFAULTS if k != "mode" and (v := getattr(a, k)) is not None})
        if a.mode == "ask":
            planner = Planner(a.file)
            opt = ask(opt, planner)
            if planner.path.suffix.lower() == ".3mf":
                planner = None           # may hold more plates than the preview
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
            import_libs()            # also needed when there was no preview
            log("Changed." if run_file(target, opt, log, planner) else "Not changed.")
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
