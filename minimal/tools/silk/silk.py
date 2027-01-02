"""Minimalist silkscreen pass (idempotent).

usage: kpy.sh silk.py in.kicad_pcb out.kicad_pcb
- refs -> Fab layer (0.5 mm), values/other fields hidden
- all footprint silk graphics removed
- pin-1 dot for multi-pin ICs/transistors, cathode bar for diodes/LEDs
- function labels for user-facing parts, rail names on power test points
- one board-ID line on the bottom
"""
import pcbnew, sys, re, math

IN, OUT = sys.argv[1], sys.argv[2]
b = pcbnew.LoadBoard(IN)
MM = pcbnew.FromMM
mm = pcbnew.ToMM
TAG = 'msilk'                      # marks items this script created

LABELS = {'J3': 'JTAG', 'J4': '12V', 'J5': 'USB', 'J6': 'ETH1', 'J8': 'ETH2', 'J7': 'SD', 'J9': 'I2C', 'J10': 'RS485', 'J11': 'MOTOR', 'J12': 'RS232',
          'SW1': 'BOOT', 'D2': 'PWR', 'D3': 'USR'}
BOARD_ID = 'i.MX6 minimal · rev A'
TXT_H, TXT_T, LINE_W = 1.0, 0.15, 0.15
DOT_R = 0.12                       # + stroke 0.15 -> ~0.4 mm dot
PAD_CLR = 0.2                      # silk-to-pad clearance used for placement
EDGE_CLR = 0.5

def prefix(r): return re.match(r'[A-Z#]*', r).group(0)

def rail_name(net):
    if net == 'GND': return 'GND'
    m = re.match(r'\+(\d+V\d*)', net)
    return m.group(1) if m else None

edge = b.GetBoardEdgesBoundingBox()
EB = (mm(edge.GetLeft()) + EDGE_CLR, mm(edge.GetTop()) + EDGE_CLR,
      mm(edge.GetRight()) - EDGE_CLR, mm(edge.GetBottom()) - EDGE_CLR)

def rect(bb, g=0.0):
    return (mm(bb.GetLeft()) - g, mm(bb.GetTop()) - g, mm(bb.GetRight()) + g, mm(bb.GetBottom()) + g)

def hit(a, c): return a[0] < c[2] and c[0] < a[2] and a[1] < c[3] and c[1] < a[3]
def inside(a): return a[0] >= EB[0] and a[1] >= EB[1] and a[2] <= EB[2] and a[3] <= EB[3]

# ---------- pass 1: strip ----------
to_remove = []   # removed last: fp.Remove() breaks SWIG typing for later calls
for fp in b.GetFootprints():
    flip = fp.IsFlipped()
    fab = pcbnew.B_Fab if flip else pcbnew.F_Fab
    for it in list(fp.GraphicalItems()):
        if it.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            to_remove.append((fp, it))
    ref = [f for f in fp.GetFields() if f.GetName() == 'Reference'][0]
    ref.SetLayer(fab); ref.SetVisible(True); ref.SetMirrored(flip)
    ref.SetTextSize(pcbnew.VECTOR2I(MM(0.5), MM(0.5))); ref.SetTextThickness(MM(0.08))
    ref.SetPosition(fp.GetPosition())
    for f in fp.GetFields():
        if f.GetName() != 'Reference':
            f.SetVisible(False)

# obstacles: pads per side (through-hole pads count on both)
obst = {pcbnew.F_SilkS: [], pcbnew.B_SilkS: []}
for fp in b.GetFootprints():
    for p in fp.Pads():
        r = rect(p.GetBoundingBox(), PAD_CLR)
        if p.IsOnLayer(pcbnew.F_Cu) or p.IsOnLayer(pcbnew.F_Mask): obst[pcbnew.F_SilkS].append(r)
        if p.IsOnLayer(pcbnew.B_Cu) or p.IsOnLayer(pcbnew.B_Mask): obst[pcbnew.B_SilkS].append(r)
placed = {pcbnew.F_SilkS: [], pcbnew.B_SilkS: []}
report = {'dots': 0, 'bars': 0, 'labels': [], 'unplaced': []}

def add_line(fp, layer, a, c):
    s = pcbnew.PCB_SHAPE(fp); s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(pcbnew.VECTOR2I(MM(a[0]), MM(a[1]))); s.SetEnd(pcbnew.VECTOR2I(MM(c[0]), MM(c[1])))
    s.SetLayer(layer); s.SetWidth(MM(LINE_W)); fp.Add(s); return s

def add_dot(fp, layer, x, y):
    s = pcbnew.PCB_SHAPE(fp); s.SetShape(pcbnew.SHAPE_T_CIRCLE); s.SetFilled(True)
    s.SetCenter(pcbnew.VECTOR2I(MM(x), MM(y))); s.SetEnd(pcbnew.VECTOR2I(MM(x + DOT_R), MM(y)))
    s.SetLayer(layer); s.SetWidth(MM(LINE_W)); fp.Add(s); return s

POL_GAP = 0.4                      # labels keep >= 0.4 mm from pin-1 dots / cathode bars (no fake overlines)
polmarks = {pcbnew.F_SilkS: [], pcbnew.B_SilkS: []}
def grow(o, g): return (o[0] - g, o[1] - g, o[2] + g, o[3] + g)
def free(layer, r): return inside(r) and not any(hit(r, o) for o in obst[layer]) and not any(hit(r, o) for o in placed[layer]) and not any(hit(r, grow(o, POL_GAP)) for o in polmarks[layer])

def pad1(fp):
    pads = list(fp.Pads())
    for n in ('1', 'A1'):
        for p in pads:
            if p.GetNumber() == n: return p
    # BGA without an A1 ball (depopulated corner): first ball in row-letter / column order
    def key(p):
        m = re.fullmatch(r'([A-Z]+)(\d+)', p.GetNumber())
        return (len(m.group(1)), m.group(1), int(m.group(2))) if m else None
    bga = [(key(p), p) for p in pads if key(p)]
    return min(bga, key=lambda kp: kp[0])[1] if len(bga) > 4 else None

def padbox(fp):
    rs = [rect(p.GetBoundingBox()) for p in fp.Pads()]
    return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))

# ---------- pass 2: polarity marks ----------
for fp in b.GetFootprints():
    r = fp.GetReference(); px = prefix(r)
    layer = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
    pads = list(fp.Pads())
    p1 = pad1(fp)
    if p1 is None or len(pads) < 2: continue
    if px in ('U', 'Q') and len(pads) >= 3:
        bx = padbox(fp); pr = rect(p1.GetBoundingBox()); c = mm(p1.GetPosition().x), mm(p1.GetPosition().y)
        x, y = c
        gap = 0.25 + DOT_R + LINE_W / 2
        e = 0.05
        if pr[0] <= bx[0] + e: x = bx[0] - gap
        elif pr[2] >= bx[2] - e: x = bx[2] + gap
        if pr[1] <= bx[1] + e: y = bx[1] - gap
        elif pr[3] >= bx[3] - e: y = bx[3] + gap
        if (x, y) == c:            # pin 1 not on the periphery: fall back to nearest corner
            x = bx[0] - gap if c[0] - bx[0] < bx[2] - c[0] else bx[2] + gap
            y = bx[1] - gap if c[1] - bx[1] < bx[3] - c[1] else bx[3] + gap
        rr = DOT_R + LINE_W / 2
        add_dot(fp, layer, x, y); placed[layer].append((x - rr, y - rr, x + rr, y + rr)); polmarks[layer].append(placed[layer][-1]); report['dots'] += 1
    elif px == 'D' and len(pads) == 2:
        p2 = [p for p in pads if p.GetNumber() != p1.GetNumber()][0]
        a = (mm(p1.GetPosition().x), mm(p1.GetPosition().y)); c2 = (mm(p2.GetPosition().x), mm(p2.GetPosition().y))
        dx, dy = a[0] - c2[0], a[1] - c2[1]; L = math.hypot(dx, dy) or 1; ux, uy = dx / L, dy / L
        pr = rect(p1.GetBoundingBox())
        half_along = abs(ux) * (pr[2] - pr[0]) / 2 + abs(uy) * (pr[3] - pr[1]) / 2
        half_perp = abs(uy) * (pr[2] - pr[0]) / 2 + abs(ux) * (pr[3] - pr[1]) / 2
        d = half_along + 0.45
        cx, cy = a[0] + ux * d, a[1] + uy * d
        s, t = (-uy * half_perp, ux * half_perp)
        add_line(fp, layer, (cx + s, cy + t), (cx - s, cy - t))
        w = LINE_W / 2
        placed[layer].append((min(cx + s, cx - s) - w, min(cy + t, cy - t) - w, max(cx + s, cx - s) + w, max(cy + t, cy - t) + w))
        polmarks[layer].append(placed[layer][-1]); report['bars'] += 1

# ---------- pass 3: function labels ----------
def make_text(parent, s, layer, x, y, mirror):
    t = pcbnew.PCB_TEXT(parent); t.SetText(s); t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(MM(TXT_H), MM(TXT_H))); t.SetTextThickness(MM(TXT_T))
    t.SetMirrored(mirror); t.SetTextAngleDegrees(0)
    t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER); t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
    t.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
    try: t.SetKeepUpright(True)
    except Exception:
        pass  # older KiCad text items have no keep-upright flag: the text stays as placed
    return t

def place_label(fp, s, prefer_right=False):
    layer = pcbnew.B_SilkS if fp.IsFlipped() else pcbnew.F_SilkS
    body = rect(fp.GetBoundingBox(False, False))      # body without text
    t = make_text(fp, s, layer, 0, 0, fp.IsFlipped())
    tb = rect(t.GetBoundingBox()); w, h = tb[2] - tb[0], tb[3] - tb[1]
    cx, cy = (body[0] + body[2]) / 2, (body[1] + body[3]) / 2
    bc = ((EB[0] + EB[2]) / 2, (EB[1] + EB[3]) / 2)
    g = 0.35
    cands = []
    for k in range(0, 25):                            # slide along each side
        for sgn in ((0,) if k == 0 else (1, -1)):
            o = sgn * k * 0.4
            cands += [(cx + o, body[3] + g + h / 2), (cx + o, body[1] - g - h / 2),
                      (body[2] + g + w / 2, cy + o), (body[0] - g - w / 2, cy + o)]
    # prefer the side facing the board centre, then closeness to the part
    cands.sort(key=lambda p: (math.hypot(p[0] - cx, p[1] - cy) > max(w, h) + 3,
                              math.hypot(p[0] - bc[0], p[1] - bc[1]) - math.hypot(cx - bc[0], cy - bc[1]) > 0,
                              math.hypot(p[0] - cx, p[1] - cy)))
    if prefer_right:      # test points: label right of the point, centred, same gap everywhere
        cands = [(body[2] + g + w / 2, cy), (body[0] - g - w / 2, cy)] + cands
    # ownership: a label must sit closer to its own part than to any other part on that side,
    # so e.g. 'RS485' can't read as the label of a neighbouring IC (falls back if impossible)
    others = [rect(g.GetBoundingBox(False, False)) for g in b.GetFootprints()
              if g.GetReference() != fp.GetReference() and g.IsFlipped() == fp.IsFlipped()]
    def rdist(r1, r2):
        dx = max(r2[0] - r1[2], r1[0] - r2[2], 0); dy = max(r2[1] - r1[3], r1[1] - r2[3], 0)
        return math.hypot(dx, dy)
    def owned(r):
        d0 = rdist(r, body)
        return all(rdist(r, o) > d0 + 0.2 for o in others if rdist(r, o) < d0 + 3)
    for pass_ in (0, 1):
        for x, y in cands:
            r = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            if free(layer, r) and (pass_ == 1 or owned(r)):
                t.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y))); fp.Add(t); placed[layer].append(r)
                report['labels'].append(f'{fp.GetReference()}:{s}' + ('' if pass_ == 0 else '(not-owned)')); return True
    report['unplaced'].append(f'{fp.GetReference()}:{s}'); return False

for fp in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
    r = fp.GetReference(); px = prefix(r)
    if r in LABELS:
        place_label(fp, LABELS[r])
    elif px == 'TP':
        pads = list(fp.Pads())
        n = rail_name(pads[0].GetNetname()) if pads else None
        if n: place_label(fp, n, prefer_right=True)

# ---------- pass 4: board ID (bottom, mirrored, bottom-centre) ----------
for d in list(b.GetDrawings()):
    if isinstance(d, pcbnew.PCB_TEXT) and d.GetText() == BOARD_ID: b.Remove(d)
t = make_text(b, BOARD_ID, pcbnew.B_SilkS, 0, 0, True)
tb = rect(t.GetBoundingBox()); w, h = tb[2] - tb[0], tb[3] - tb[1]
xc = (EB[0] + EB[2]) / 2
for dy in [i * 0.5 for i in range(0, 40)]:
    done = False
    for dx in [0] + [s * k for k in range(2, 60, 2) for s in (1, -1)]:
        x, y = xc + dx, EB[3] - 2.5 - h / 2 - dy
        r = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        if free(pcbnew.B_SilkS, r):
            t.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y))); b.Add(t); placed[pcbnew.B_SilkS].append(r); done = True; break
    if done: break

# board text/line defaults live in the .kicad_pro (see silkpro.py)
for fp, it in to_remove:
    fp.Remove(it)
b.Save(OUT)
print('dots', report['dots'], 'bars', report['bars'])
print('labels', ' '.join(report['labels']))
print('unplaced', report['unplaced'])
