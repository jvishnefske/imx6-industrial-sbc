"""Peripherals pass 2 board update (2026-11-20).
 - netlist sync for J11 (2x18), U19 SO1/SO2, new DNP Y4/R255/C288 (125 MHz option)
 - bottom side = U1 + U2 only (hand assembly): every other footprint flipped to top
 - layout D: USB/PD cluster shifted rigidly to the north-west; both RJ45 on the north edge
   east of it (opening -y = outward), HX5008NL magnetics directly behind (line side north),
   KSZ9893 + all its passives on top behind the magnetics; U9 1.2 V next to U8;
   microSD to the east edge (slot east); LEDs + BOOT switch to the east edge.
usage: kpy_geo.sh place_front.py in.kicad_pcb netlist.xml out.kicad_pcb [log.json]"""
import sys, re, math
import pcbnew
import xml.etree.ElementTree as ET
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

IN, NETF, OUT = (pg.path(x) for x in sys.argv[1:4])
LOG = pg.path(sys.argv[4]) if len(sys.argv) > 4 else None
MM = pcbnew.FromMM; mm = pcbnew.ToMM
FD = '/nix/store/rf24l1v1pqvnvf31kdy21jgif6micyi4-kicad-footprints-9969403365/share/kicad/footprints'
REX = '/home/j/Documents/Kicad/imx6-openrex-kicad-port/minimal/rex.pretty'
b = pcbnew.LoadBoard(IN)
log = {'moved': {}, 'flipped': [], 'notes': []}

# ---------------------------------------------------------------- netlist
t = ET.parse(NETF)
comps = {}
for c in t.iter('comp'):
    sp = c.find('sheetpath')
    props = {p.get('name'): p.get('value') for p in c.findall('property')}
    comps[c.get('ref')] = dict(value=c.findtext('value'), fp=c.findtext('footprint'), path=sp.get('tstamps') + c.findtext('tstamps').split()[0],
                               lcsc=props.get('LCSC', ''), dnp='dnp' in props, sheet=sp.get('names'),
                               xtra={k: v for k, v in props.items() if k not in ('Sheetname', 'Sheetfile', 'LCSC', 'dnp', 'exclude_from_bom',
                                     'exclude_from_board', 'Description', 'Datasheet') and not k.startswith('ki_')})
padnet = {}
for n in t.iter('net'):
    for d in n.iter('node'): padnet[(d.get('ref'), d.get('pin'))] = n.get('name')

def esc(name):
    if name.startswith(('unconnected-(', 'Net-(')):
        i = name.index('(')
        return name[:i + 1] + name[i + 1:].replace('/', '{slash}')
    return name

def netitem(name):
    ni = b.FindNet(esc(name))
    if ni is None:
        ni = pcbnew.NETINFO_ITEM(b, esc(name)); b.Add(ni)
    return ni

def load_fp(fpid):
    lib, name = fpid.split(':')
    f = pcbnew.FootprintLoad(REX if lib == 'rex' else FD + '/' + lib + '.pretty', name)
    assert f is not None, fpid
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    return f

def setfield(fp, name, val):
    for f in fp.GetFields():
        if f.GetName() == name:
            f.SetText(val); return
    f = pcbnew.PCB_FIELD(fp, 0, name); f.SetText(val); f.SetVisible(False); f.SetLayer(pcbnew.F_Fab)
    fp.AddField(f) if hasattr(fp, 'AddField') else fp.Add(f)

def apply_nets(fp, ref):
    c = comps[ref]
    fp.SetReference(ref); fp.SetValue(c['value']); fp.SetPath(pcbnew.KIID_PATH(c['path']))
    if c['lcsc']: setfield(fp, 'LCSC', c['lcsc'])
    for k, v in c['xtra'].items(): setfield(fp, k, v)
    if hasattr(fp, 'SetDNP'): fp.SetDNP(c['dnp'])
    for p in fp.Pads():
        num = p.GetNumber()
        if not num: continue
        n = padnet.get((ref, num))
        if n is not None: p.SetNet(netitem(n))
        else: p.SetNetCode(0)

fps = {f.GetReference(): f for f in b.GetFootprints()}
# J11: 2x20 -> 2x18, same origin / rotation
old = fps['J11']
pos, rot = old.GetPosition(), old.GetOrientationDegrees()
nf = load_fp(comps['J11']['fp']); b.Add(nf); nf.SetPosition(pos); nf.SetOrientationDegrees(rot)
apply_nets(nf, 'J11'); b.Remove(old); fps['J11'] = nf
apply_nets(fps['U19'], 'U19')
for ref in ('Y4', 'R255', 'C288'):
    if ref not in fps:
        f = load_fp(comps[ref]['fp']); b.Add(f); apply_nets(f, ref); fps[ref] = f
        f.SetPosition(pcbnew.VECTOR2I(MM(60), MM(60)))
        if hasattr(f, 'SetExcludedFromBOM'): f.SetExcludedFromBOM(False)

# ---------------------------------------------------------------- bottom side = U1/U2 only
for ref, f in fps.items():
    if f.IsFlipped() and ref not in ('U1', 'U2'):
        f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM if hasattr(pcbnew, 'FLIP_DIRECTION_TOP_BOTTOM') else False)
        log['flipped'].append(ref)

# ---------------------------------------------------------------- geometry helpers
E = b.GetBoardEdgesBoundingBox(); EX0, EY0, EX1, EY1 = mm(E.GetLeft()), mm(E.GetTop()), mm(E.GetRight()), mm(E.GetBottom())

def cyard(f):
    side = pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd
    try:
        bb = f.GetCourtyard(side).BBox()
        if bb.GetWidth() > 0: return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
    except Exception:
        pass  # no usable courtyard on this footprint: fall back to its bounding box below
    bb = f.GetBoundingBox(False, False)
    return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))

def is_tht(f): return any(p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) for p in f.Pads())
def hit(a, c, g=0.0): return a[0] < c[2] + g and c[0] < a[2] + g and a[1] < c[3] + g and c[1] < a[3] + g

ends = {}
TRK_F, TRK_ALL = [], []
for tr in b.GetTracks():
    if tr.GetClass() == 'PCB_VIA':
        p = tr.GetPosition(); r = mm(tr.GetWidth(pcbnew.F_Cu) if hasattr(tr, 'GetWidth') else tr.GetWidth()) / 2
        bx = (mm(p.x) - r, mm(p.y) - r, mm(p.x) + r, mm(p.y) + r); TRK_F.append(bx); TRK_ALL.append(bx)
        ends.setdefault(tr.GetNetCode(), []).append(p)
    else:
        s, e = tr.GetStart(), tr.GetEnd(); w = mm(tr.GetWidth()) / 2
        bx = (min(mm(s.x), mm(e.x)) - w, min(mm(s.y), mm(e.y)) - w, max(mm(s.x), mm(e.x)) + w, max(mm(s.y), mm(e.y)) + w)
        TRK_ALL.append(bx)
        if tr.GetLayer() == pcbnew.F_Cu: TRK_F.append(bx)
        ends.setdefault(tr.GetNetCode(), []).extend([s, e])
TRACKED = {r for r, f in fps.items() if any(any(p.HitTest(q) for q in ends.get(p.GetNetCode(), ())) for p in f.Pads() if p.GetNetCode() > 0)}
BOTTOM_KEEP = [cyard(fps['U1']), cyard(fps['U2'])]

MOVING = set()
import numpy as np
CY = {}                                   # cached courtyard per footprint at its current pose
def refresh(ref): CY[ref] = cyard(fps[ref])
for _r in fps: refresh(_r)
THT = {r: is_tht(f) for r, f in fps.items()}
TRKF = np.array(TRK_F) if TRK_F else np.zeros((0, 4)); TRKA = np.array(TRK_ALL) if TRK_ALL else np.zeros((0, 4))
def obst_array(ref):
    tht = THT[ref]
    rows = [CY[r] for r in fps if r != ref and r not in MOVING and (tht or r not in ('U1', 'U2'))]
    return np.vstack([np.array(rows), TRKA if tht else TRKF])

def lim_for(edge_ok):
    lim = [EX0 + 0.3, EY0 + 0.3, EX1 - 0.3, EY1 - 0.3]
    if 'N' in edge_ok: lim[1] = EY0 - 1.0
    if 'E' in edge_ok: lim[2] = EX1 + 1.0
    return lim

def clear(c, O, lim, g=0.05):
    if c[0] < lim[0] or c[1] < lim[1] or c[2] > lim[2] or c[3] > lim[3]: return False
    return not np.any((O[:, 0] < c[2] + g) & (c[0] < O[:, 2] + g) & (O[:, 1] < c[3] + g) & (c[1] < O[:, 3] + g))

def free_at(f, edge_ok=()):
    ref = f.GetReference(); refresh(ref)
    return clear(CY[ref], obst_array(ref), lim_for(edge_ok))

def set_xy(f, x, y, rot=None):
    if rot is not None: f.SetOrientationDegrees(rot)
    f.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
    refresh(f.GetReference())

def spiral(ref, tx, ty, rots=(0, 90, 180, 270), step=0.25, rmax=20, edge_ok=()):
    f = fps[ref]; MOVING.add(ref)
    O = obst_array(ref); lim = lim_for(edge_ok)
    rel = {}
    for rot in rots:                      # courtyard relative to origin, per rotation (one SWIG call each)
        set_xy(f, 0, 0, rot); rel[rot] = CY[ref]
    for rr in [i * step for i in range(int(rmax / step) + 1)]:
        n = max(4, int(8 * rr / step))
        cand = [(tx, ty)] if rr == 0 else [(tx + rr * math.cos(2 * math.pi * q / n), ty + rr * math.sin(2 * math.pi * q / n)) for q in range(n)]
        for x, y in cand:
            x, y = round(x / 0.05) * 0.05, round(y / 0.05) * 0.05
            for rot in rots:
                c0 = rel[rot]; c = (c0[0] + x, c0[1] + y, c0[2] + x, c0[3] + y)
                if clear(c, O, lim):
                    set_xy(f, x, y, rot)
                    MOVING.discard(ref); log['moved'][ref] = (round(x, 2), round(y, 2), rot)
                    return True
    MOVING.discard(ref)
    set_xy(f, tx, ty, rots[0]); c = cyard(f)
    blk = [r for r, g in fps.items() if r != ref and r not in MOVING and hit(c, cyard(g), 0.05)]
    ntr = sum(1 for o in (TRK_ALL if is_tht(f) else TRK_F) if hit(c, o, 0.05))
    raise RuntimeError('no spot for %s near %s cy %s blockers %s tracks %d' % (ref, (tx, ty), [round(v, 1) for v in c], blk, ntr))


def bump_place(ref, x, y, rot=0):
    """place ref exactly; small untracked 2-pad parts in the way are re-homed nearby"""
    f = fps[ref]; MOVING.add(ref); set_xy(f, x, y, rot); c = cyard(f)
    blk = [r for r, g in fps.items() if r != ref and r not in MOVING and hit(c, cyard(g), 0.05)]
    bad = [r for r in blk if r in TRACKED or len(list(fps[r].Pads())) > 3 or r in ('U1', 'U2')]
    if bad: raise RuntimeError('bump_place %s blocked by %s' % (ref, bad))
    MOVING.discard(ref)
    for r in blk:
        o = fps[r].GetPosition(); log.setdefault('bumped', {})[r] = (round(mm(o.x), 2), round(mm(o.y), 2))
        spiral(r, mm(o.x), mm(o.y), step=0.25, rmax=12)
    log['moved'][ref] = (round(x, 2), round(y, 2), rot)

def pad_xy(ref, num):
    for p in fps[ref].Pads():
        if p.GetNumber() == num: return mm(p.GetPosition().x), mm(p.GetPosition().y)
    return None

# ---------------------------------------------------------------- groups
ETH = {r for r, c in comps.items() if 'ETHERNET' in c['sheet']}
OPT = {'Y4', 'R255', 'C288'}
U9G = {'U9', 'C177', 'C178', 'C179', 'FB8'}
SD = {'J7', 'R50', 'R175', 'R176', 'R177', 'R178'}
LEDS = {'D2', 'D3', 'Q1', 'Q2', 'R113', 'R114', 'R115'}
FIXED_EXCL = ETH | SD | LEDS | {'SW1', 'J11', 'U19'}
assert not (TRACKED & (ETH | SD | LEDS | {'SW1'})), TRACKED & (ETH | SD | LEDS | {'SW1'})

# USB/PD cluster: everything (not tracked) in the north-east USB box except the groups above
BOX = (94.0, 49.0, 134.0, 69.5)
USB = {r for r, f in fps.items() if r not in FIXED_EXCL and r not in ('U1', 'U2') and r not in TRACKED
       and not r.startswith(('MH', 'FID')) and (lambda c: c[0] >= BOX[0] and c[1] >= BOX[1] and c[2] <= BOX[2] and c[3] <= BOX[3])(cyard(f))}
log['usb_group'] = sorted(USB)
# jacks as far east as MH2 allows; USB cluster shifted west just enough to clear them
mh2 = cyard(fps['MH2'])
J8x = mh2[0] - 0.25 - 13.34
J6x = J8x - 19.56 - 0.25
ux1 = max(cyard(fps[r])[2] for r in USB)
DX = round((J6x - 6.22 - 0.3) - ux1, 2)
MOVING |= USB | ETH | SD | LEDS | {'SW1'} | OPT
for r in USB:
    f = fps[r]; p = f.GetPosition(); f.SetPosition(pcbnew.VECTOR2I(p.x + MM(DX), p.y)); refresh(r)
for r in USB: MOVING.discard(r)
bad = [r for r in USB if not free_at(fps[r], edge_ok=('N',))]
log['usb_dx'] = DX; log['usb_conflicts_after_shift'] = bad
for r in bad:  # nudge any conflicting member locally
    c = fps[r].GetPosition(); spiral(r, mm(c.x), mm(c.y), rmax=6)

# park every movable group off-board so it doesn't block itself
for k, r in enumerate(sorted(MOVING)):
    set_xy(fps[r], 300.0 + 30.0 * (k % 30), 300.0 + 30.0 * (k // 30))

# RJ45: north edge, opening -y outward at rot 0, front face (fab y=-8) flush with the edge
FRONT = EY0 + 8.0
for ref, x in (('J6', J6x), ('J8', J8x)):
    MOVING.discard(ref); set_xy(fps[ref], x, FRONT, 0)
    if not free_at(fps[ref], edge_ok=('N',)): spiral(ref, x, FRONT, rots=(0,), step=0.25, rmax=3, edge_ok=('N',))
    log['moved'][ref] = (round(mm(fps[ref].GetPosition().x), 2), round(mm(fps[ref].GetPosition().y), 2), 0)
# magnetics directly behind, rot 0 (line side -y faces the jack)
ty = cyard(fps['J8'])[3] + 0.2 + 10.08
# CPU support parts (R15/R30/R54/R61/R62) end at x~114.6: magnetics packed between them and the east edge
spiral('T2', EX1 - 0.3 - 7.4 - 0.1, ty, rots=(0,), step=0.25, rmax=6)
t2 = cyard(fps['T2'])
bump_place('T1', t2[0] - 0.25 - 6.88, ty, 0)

# KSZ9893 behind the magnetics, between them
t1, t2 = cyard(fps['T1']), cyard(fps['T2'])
spiral('U8', (t1[0] + t2[2]) / 2, max(t1[3], t2[3]) + 6.0, rots=(0, 90, 180, 270), step=0.25, rmax=14)

# passives of the Ethernet sheet: target = centroid of the pads they share with U8/T/J
def target(ref):
    pts = []
    for (r, pn), nm in padnet.items():
        if r != ref or re.search(r'^(GND|unconnected)', nm.split('/')[-1]): continue
        for (r2, p2), n2 in padnet.items():
            if n2 == nm and r2 in ('U8', 'T1', 'T2', 'J6', 'J8', 'U9') and r2 != ref:
                xy = pad_xy(r2, p2)
                if xy: pts.append(xy)
    if not pts:
        c = fps['U8'].GetPosition(); return mm(c.x), mm(c.y)
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)

for ref in ('U9',) + tuple(sorted(U9G - {'U9'})):
    if ref == 'U9':
        u = cyard(fps['U8']); spiral('U9', u[2] + 4.0, (u[1] + u[3]) / 2, step=0.25, rmax=16)
    else:
        x, y = target(ref); spiral(ref, x, y, step=0.25, rmax=12)
rest = sorted(ETH - {'U8', 'T1', 'T2', 'J6', 'J8'} - U9G - OPT,
              key=lambda r: (0 if r.startswith('Y') else 1 if r.startswith('C') else 2, r))
for ref in rest:
    x, y = target(ref); spiral(ref, x, y, step=0.25, rmax=14)

# 125 MHz option near the ENET_REF_CLK ball (U1 V22), top side west of U1
bx, by = pad_xy('U1', 'V22')
spiral('Y4', bx - 9.0, by, step=0.25, rmax=12)
y4 = fps['Y4'].GetPosition()
spiral('R255', mm(y4.x) + 2.5, mm(y4.y), step=0.25, rmax=8)
spiral('C288', mm(y4.x) - 2.5, mm(y4.y), step=0.25, rmax=8)

# microSD to the east edge, slot facing east (rot 270), with its pull-ups / series R
def edge_scan(ref, edge, rot, ys, inset):
    """slide ref along a vertical board edge (connector opening flush with the edge); first free y wins"""
    f = fps[ref]; MOVING.add(ref)
    set_xy(f, 0, 0, rot); c0 = CY[ref]
    O = obst_array(ref); lim = lim_for(('E',) if edge == 'E' else ())
    if edge == 'W': lim[0] = EX0 - 1.0
    for y in ys:
        x = (EX0 - c0[0] - inset) if edge == 'W' else (EX1 - c0[2] + inset)
        c = (c0[0] + x, c0[1] + y, c0[2] + x, c0[3] + y)
        if clear(c, O, lim):
            set_xy(f, x, y, rot); MOVING.discard(ref); log['moved'][ref] = (round(x, 2), round(y, 2), rot); return edge, y
    for y in ys:                          # second pass: allow bumping up to 2 small untracked 2-pad parts
        x = (EX0 - c0[0] - inset) if edge == 'W' else (EX1 - c0[2] + inset)
        c = (c0[0] + x, c0[1] + y, c0[2] + x, c0[3] + y)
        if c[1] < lim[1] or c[3] > lim[3]: continue
        blk = [r for r in fps if r != ref and r not in MOVING and hit(c, CY[r], 0.05) and (THT[ref] or r not in ('U1', 'U2'))]
        trk = (TRKA if THT[ref] else TRKF)
        if np.any((trk[:, 0] < c[2]) & (c[0] < trk[:, 2]) & (trk[:, 1] < c[3]) & (c[1] < trk[:, 3])): continue
        if 0 < len(blk) <= 2 and all(r not in TRACKED and len(list(fps[r].Pads())) == 2 for r in blk):
            set_xy(f, x, y, rot); MOVING.discard(ref); log['moved'][ref] = (round(x, 2), round(y, 2), rot)
            for r in blk:
                o = fps[r].GetPosition(); log.setdefault('bumped', {})[r] = (round(mm(o.x), 2), round(mm(o.y), 2))
                spiral(r, mm(o.x) + (8 if edge == 'W' else -8), mm(o.y), step=0.25, rmax=12)
            return edge, y
    MOVING.discard(ref); return None

# microSD: west edge preferred (SD3 series resistors R1/R38/R39 sit NW of U1), slot outward
ys = sorted([60 + 0.5 * i for i in range(170)], key=lambda y: abs(y - 92))
got = edge_scan('J7', 'W', 90, ys, inset=0.0) or edge_scan('J7', 'E', 270, ys, inset=0.0)
if not got:
    f = fps['J7']
    for edge, rot in (('W', 90), ('E', 270)):
        set_xy(f, 0, 0, rot); c0 = CY['J7']
        for y in (70, 80, 92, 100, 110, 125, 135):
            x = (EX0 - c0[0]) if edge == 'W' else (EX1 - c0[2])
            c = (c0[0] + x, c0[1] + y, c0[2] + x, c0[3] + y)
            blk = [r for r in fps if r != 'J7' and r not in MOVING and hit(c, CY[r], 0.05) and (THT['J7'] or r not in ('U1', 'U2'))]
            print('J7', edge, y, [round(v, 1) for v in c], blk)
    raise SystemExit('no edge spot for J7')
log['J7_edge'] = got
j7 = cyard(fps['J7'])
for ref in ('R175', 'R176', 'R177', 'R178', 'R50'):
    spiral(ref, j7[0] - 2.0, (j7[1] + j7[3]) / 2, step=0.25, rmax=10)

# BOOT switch + status LEDs: west edge, north of the Qwiic connector (east edge is taken by the magnetics)
spiral('SW1', EX0 + 3.6, 71.0, rots=(90, 270), step=0.25, rmax=10)
sw = CY['SW1']
spiral('D2', sw[2] + 1.6, sw[1] - 1.5, rots=(90, 270, 0), step=0.25, rmax=8)
spiral('D3', sw[2] + 3.4, sw[1] - 1.5, rots=(90, 270, 0), step=0.25, rmax=8)
for ref in ('Q1', 'R113', 'Q2', 'R114', 'R115'):
    d = fps['D2' if ref in ('Q1', 'R113') else 'D3'].GetPosition()
    spiral(ref, mm(d.x) + 1.0, mm(d.y) + 4.5, step=0.25, rmax=10)   # below the LEDs: clear of cathode bars

# final sanity: nothing on the bottom except U1/U2, all parts on board
bot = [f.GetReference() for f in b.GetFootprints() if f.IsFlipped() and f.GetReference() not in ('U1', 'U2')]
assert not bot, bot
log['tracked_untouched'] = sorted(TRACKED)
b.Save(OUT)
if LOG: pg.write_json(LOG, log, indent=1)
print('usb dx', DX, 'flipped', len(log['flipped']), 'moved', len(log['moved']))
for r in ('J4', 'J5', 'J6', 'J8', 'T1', 'T2', 'U8', 'U9', 'J7', 'SW1', 'D2', 'D3', 'Y4'):
    f = fps[r]; print(r, round(mm(f.GetPosition().x), 2), round(mm(f.GetPosition().y), 2), f.GetOrientationDegrees(), [round(v, 1) for v in cyard(f)])
