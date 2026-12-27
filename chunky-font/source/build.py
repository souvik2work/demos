"""Build every Bhondu font file.  python3 source/build.py"""
import os, sys, math
import numpy as np
from shapely.geometry import Polygon, MultiPolygon
from shapely.geometry.polygon import orient
from shapely import transform
from shapely.ops import unary_union
from shapely import affinity
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont
sys.path.insert(0, os.path.dirname(__file__))
from glyphs import G, D, P, UNI
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fonts')
FAMILY, VERSION = 'Bhondu', '0.100'
GAP, MIN = 34, 26          # look-spacing and closest touch between letters
EDGE, LINE = 18, 24        # Edge layer growth, extra Outline growth
DEPTH = (84, -112)         # block shadow direction

def soften(s, out=16, inn=9):
    s = s.buffer(inn, quad_segs=20).buffer(-inn-out, quad_segs=20).buffer(out, quad_segs=20)
    return s

# ---- bouncy set: each corner of the letter box is pushed (dx, dy): TL TR BR BL
WARP = [((-22,28),(20,-34),(-14,-26),(16,22)), ((18,-40),(26,22),(-20,30),(-26,-22)),
        ((26,-6),(-24,34),(22,-24),(-16,-30)), ((-28,-24),(-6,30),(26,24),(24,-28)),
        ((10,36),(-30,-20),(12,26),(-28,-16))]
BOUNCE = 1.35
PICK = dict(A=2,B=0,C=3,D=1,E=0,F=1,G=2,H=4,I=1,J=3,K=0,L=2,M=4,N=1,O=3,P=0,Q=1,R=2,S=1,T=3,U=0,V=2,W=0,X=1,Y=4,Z=3)
def warp(s, k):
    x0, _, x1, _ = s.bounds; tl, tr, br, bl = WARP[k]
    def f(c):
        u = (c[:,0]-x0)/(x1-x0); v = c[:,1]/740
        g = lambda i: BOUNCE*((1-u)*v*tl[i]+u*v*tr[i]+u*(1-v)*br[i]+(1-u)*(1-v)*bl[i])
        return c+np.c_[g(0), g(1)]
    return transform(s, f)

def sweep(s, d):
    parts = [s, affinity.translate(s, *d)]
    for g in getattr(s, 'geoms', [s]):
        for ring in [g.exterior, *g.interiors]:
            c = np.array(ring.coords)
            for a, b in zip(c[:-1], c[1:]):
                q = Polygon([a, b, b+d, a+d])
                if q.area > 1e-6: parts.append(q.buffer(0.01, join_style=2))
    return unary_union(parts)

# ---- turn dense outlines into clean curves
def fit(p, t1, t2, tol, depth=0):
    n = len(p)
    if n == 2:
        d = np.hypot(*(p[1]-p[0]))/3; return [(p[0], p[0]+t1*d, p[1]+t2*d, p[1])]
    u = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]; L = u[-1]; u = u/L
    for it in range(6):
        b0,b1,b2,b3 = (1-u)**3, 3*u*(1-u)**2, 3*u*u*(1-u), u**3
        A1, A2 = b1[:,None]*t1, b2[:,None]*t2
        C = np.array([[np.sum(A1*A1), np.sum(A1*A2)], [np.sum(A1*A2), np.sum(A2*A2)]])
        r = p-(b0+b1)[:,None]*p[0]-(b2+b3)[:,None]*p[-1]
        try: a = np.linalg.solve(C, [np.sum(A1*r), np.sum(A2*r)])
        except np.linalg.LinAlgError: a = [L/3, L/3]
        if min(a) < L*.02 or max(a) > L*1.2: a = [L/3, L/3]
        q0,q1,q2,q3 = p[0], p[0]+t1*a[0], p[-1]+t2*a[1], p[-1]
        q = b0[:,None]*q0+b1[:,None]*q1+b2[:,None]*q2+b3[:,None]*q3
        e = np.hypot(*(q-p).T); k = int(e.argmax())
        if e[k] < tol: return [(q0,q1,q2,q3)]
        d1 = 3*((1-u)**2)[:,None]*(q1-q0)+6*(u*(1-u))[:,None]*(q2-q1)+3*(u*u)[:,None]*(q3-q2)
        d2 = 6*(1-u)[:,None]*(q2-2*q1+q0)+6*u[:,None]*(q3-2*q2+q1)
        den = np.sum(d1*d1, 1)+np.sum((q-p)*d2, 1)
        u = np.clip(u-np.where(abs(den) > 1e-9, np.sum((q-p)*d1, 1)/np.where(den == 0, 1, den), 0), 0, 1); u[0] = 0; u[-1] = 1
        if np.any(np.diff(u) <= 0): break
    k = min(max(k, 1), n-2); t = p[k-1]-p[k+1]; t = t/np.hypot(*t)
    return fit(p[:k+1], t1, t, tol)+fit(p[k:], -t, t2, tol)

def contour(ring, pen, ccw, tol=.7):
    c = np.array(ring.coords)[:-1]
    keep = np.hypot(*(c-np.roll(c, 1, 0)).T) > .25; c = c[keep]
    n = len(c)
    if n < 3: return
    d = np.roll(c, -1, 0)-c; ln = np.hypot(*d.T); dr = d/ln[:,None]
    turn = np.degrees(np.arccos(np.clip(np.sum(dr*np.roll(dr, 1, 0), 1), -1, 1)))
    line = ln > 22
    brk = set(np.where(turn > 28)[0])
    for i in range(n):
        if line[i]: brk |= {i, (i+1) % n}
        elif any(dr[i-1][a]*dr[i][a] < 0 for a in (0, 1)) and turn[i] <= 28: brk.add(i)
    brk = sorted(brk) or [0]
    pen.moveTo(tuple(c[brk[0]]))
    for j, s in enumerate(brk):
        e = brk[(j+1) % len(brk)]
        idx = [s]
        while True:
            idx.append((idx[-1]+1) % n)
            if idx[-1] == e: break
        p = c[idx]
        if len(p) == 2: 
            if j < len(brk)-1: pen.lineTo(tuple(p[1]))
            continue
        def tang(i, nxt):   # tangent at a break: follow a straight neighbour or the axis
            pr, nx = dr[i-1], dr[i]
            if turn[i] > 28: v = nx if nxt else pr
            elif line[i-1]: v = pr
            elif line[i]: v = nx
            else: 
                v = pr+nx
                if pr[0]*nx[0] < 0: v = np.array([0, v[1]])
                elif pr[1]*nx[1] < 0: v = np.array([v[0], 0])
            return v/np.hypot(*v)
        for q in fit(p, tang(s, True), -tang(e, False), tol): pen.curveTo(*map(tuple, q[1:]))
    pen.closePath()

def record(s):
    rp = RecordingPen()
    for g in getattr(s, 'geoms', [s]):
        if g.is_empty or g.area < 60: continue
        g = orient(g, 1)                      # PostScript direction: outer counter-clockwise
        contour(g.exterior, rp, True)
        for h in g.interiors:
            if Polygon(h).area > 60: contour(h, rp, False)
    # whole-unit points
    r = RecordingPen()
    r.value = [(o, tuple((round(x), round(y)) for x, y in a)) for o, a in rp.value]
    return r

# ---- glyph set
solid = {}
for k, s in G.items():
    solid[k] = soften(s); solid[k.lower()] = soften(warp(s, PICK[k]))
for i, (k, s) in enumerate(D.items()):
    solid[k] = soften(s); solid[k+'.alt'] = soften(warp(s, (i*2+1) % 5))
for k, s in P.items(): solid[k] = soften(s, 14, 8)

# ---- spacing by eye-distance between facing sides
ys = np.arange(-160, 860, 12)
def sides(s):
    c = []
    for g in getattr(s, 'geoms', [s]):
        for r in [g.exterior]: 
            r = r.segmentize(4); c.append(np.array(r.coords))
    c = np.concatenate(c); lo = np.full(len(ys), np.inf); hi = np.full(len(ys), -np.inf)
    b = np.round((c[:,1]+160)/12).astype(int); ok = (b >= 0) & (b < len(ys))
    np.minimum.at(lo, b[ok], c[ok,0]); np.maximum.at(hi, b[ok], c[ok,0]); return lo, hi
adv = {}
CAP = 95                                       # white space deeper than this stops counting
for k, s in solid.items():
    x0, _, x1, _ = s.bounds
    s = affinity.translate(s, 20-x0, 0); solid[k] = s; adv[k] = round(x1-x0)+40
prof = {k: sides(s) for k, s in solid.items()}
def tight(a): return np.array([a[max(0, i-2):i+3].min() for i in range(len(a))])
BAND = (ys > 20) & (ys < 720)
right = {k: adv[k]-prof[k][1] for k in solid}; rtight = {k: tight(right[k]) for k in solid}
def kern(l, r):
    L_ = prof[r][0]
    near = rtight[l]+L_; m = near[np.isfinite(near)]          # 5-row window guards diagonals too
    lo = max(MIN-m.min() if len(m) else 0, -170)
    base = np.minimum(right[l], CAP*2)[BAND]+np.minimum(L_, CAP*2)[BAND]
    ks = np.arange(math.ceil(lo), max(60, math.ceil(lo)+1))
    hit = np.clip(base[None]+ks[:,None], 0, CAP).mean(1) >= GAP+14
    return int(ks[hit.argmax()] if hit.any() else ks[0])
names = list(solid)
quiet = {'underscore', 'at'}
pairs = {}
for l in names:
    for r in names:
        if l in quiet or r in quiet: continue
        if not (l.isalpha() and len(l) == 1 or r.isalpha() and len(r) == 1 or l in D or r in D or l[:-4] in D or r[:-4] in D): continue
        k = kern(l, r)
        if abs(k) >= 6: pairs[l, r] = k
print(len(names), 'glyphs', len(pairs), 'kern pairs')

# ---- features
fea = ['languagesystem DFLT dflt;', 'languagesystem latn dflt;']
twins = [(c, c.lower()) for c in G]+[(d, d+'.alt') for d in D]
allg = ' '.join(a+' '+b for a, b in twins)
fea += [f'@any=[{allg}];', '@one=['+' '.join(a for a, _ in twins)+'];', '@two=['+' '.join(b for _, b in twins)+'];',
        'lookup flip { sub @one by @two; } flip;', 'lookup flop { sub @two by @one; } flop;', 'feature calt {']
for a, b in twins:
    for x, y, l in ((a, b, 'flip'), (b, a, 'flop')):
        if x.endswith('.alt'): continue
        fea += [f"lookup c_{x.replace('.','_')}_{'u' if l=='flip' else 'd'} {{", f"ignore sub {y} {x}';", f"sub {x} {x}' lookup {l};", f"sub {x} @any {x}' lookup {l};", '} '+f"c_{x.replace('.','_')}_{'u' if l=='flip' else 'd'};"]
fea += ['} calt;', 'feature ss01 { sub @one by @two; } ss01;', 'feature kern {']
fea += [f'pos {l} {r} {k};' for (l, r), k in pairs.items()]+['} kern;']
fea = '\n'.join(fea)

LAYERS = {}
LAYERS['Solid'] = solid
LAYERS['Edge'] = {k: s.buffer(EDGE, quad_segs=20) for k, s in solid.items()}
LAYERS['Shadow'] = {k: sweep(s, np.array(DEPTH)).buffer(3, quad_segs=8).buffer(-3, quad_segs=8) for k, s in LAYERS['Edge'].items()}
LAYERS['Outline'] = {k: s.buffer(LINE, quad_segs=20) for k, s in LAYERS['Shadow'].items()}

os.makedirs(OUT, exist_ok=True)
order = ['.notdef', 'space', 'nbspace']+names
cmap = {32: 'space', 160: 'nbspace'}
for c in G: cmap[ord(c)] = c; cmap[ord(c.lower())] = c.lower()
for k in list(D)+list(P): cmap[ord(UNI[k])] = k
def make(style):
    shapes = LAYERS[style]
    rec = {k: record(s) for k, s in shapes.items()}
    box = Polygon([(40,0),(40,700),(400,700),(400,0)])-Polygon([(100,60),(100,640),(340,640),(340,60)])
    rec['.notdef'] = record(box); rec['space'] = rec['nbspace'] = RecordingPen()
    W = {**adv, '.notdef': 440, 'space': 250, 'nbspace': 250}
    fam = f'{FAMILY} {style}'; ps = f'{FAMILY}-{style}'
    nm = dict(familyName=fam, styleName='Regular', uniqueFontIdentifier=f'{VERSION};{ps}', fullName=fam, psName=ps, version=f'Version {VERSION}',
              typographicFamily=FAMILY, typographicSubfamily=style)
    for ttf in (False, True):
        fb = FontBuilder(1000, isTTF=ttf); fb.setupGlyphOrder(order); fb.setupCharacterMap(cmap)
        gl = {}
        for k in order:
            if ttf:
                p = TTGlyphPen(None); rec[k].replay(Cu2QuPen(p, .6, reverse_direction=True)); gl[k] = p.glyph()
            else:
                p = T2CharStringPen(W[k], None); rec[k].replay(p); gl[k] = p.getCharString()
        if ttf: fb.setupGlyf(gl); lsb = {k: getattr(fb.font['glyf'][k], 'xMin', 0) for k in order}
        else:
            fb.setupCFF(ps, {'FullName': fam, 'FamilyName': FAMILY}, gl, {})
            lsb = {}
            for k in order:
                b = gl[k].calcBounds(None); lsb[k] = math.floor(b[0]) if b else 0
        fb.setupHorizontalMetrics({k: (W[k], lsb[k]) for k in order})
        fb.setupHorizontalHeader(ascent=900, descent=-260); fb.setupNameTable(nm)
        fb.setupOS2(version=4, sTypoAscender=900, sTypoDescender=-260, sTypoLineGap=0, usWinAscent=960, usWinDescent=340, sCapHeight=740, sxHeight=740,
                    usWeightClass=400, fsSelection=0x40 | 0x80, achVendID='NONE', fsType=0)
        fb.setupPost(underlinePosition=-150, underlineThickness=90)
        addOpenTypeFeaturesFromString(fb.font, fea)
        ext = 'ttf' if ttf else 'otf'; path = f'{OUT}/{ps}.{ext}'; fb.save(path)
        if ttf: 
            f = TTFont(path); f.flavor = 'woff2'; f.save(f'{OUT}/{ps}.woff2')
    print(style, {e: os.path.getsize(f'{OUT}/{ps}.{e}')//1024 for e in ('otf','ttf','woff2')}, 'KB',
          'points/glyph', sum(len(a) for r in rec.values() for _, a in r.value)//len(rec))

from multiprocessing import Pool
with Pool(min(4, os.cpu_count())) as pool: pool.map(make, LAYERS)
