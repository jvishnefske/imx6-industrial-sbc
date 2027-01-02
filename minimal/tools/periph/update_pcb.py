# Board-update tools for the peripherals pass (2026-11-20)
"""Update board from new netlist (like 'Update PCB from Schematic') + rule placement of new/reworked parts.
usage: kpy_geo.sh update_pcb.py in.kicad_pcb netlist.xml wip_dir out.kicad_pcb"""
import sys, os, re, math
import pcbnew
import xml.etree.ElementTree as ET
from shapely.geometry import box as sbox
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

IN, NETF, WIP, OUT = (pg.path(x) for x in sys.argv[1:5])
MM = pcbnew.FromMM; mm = pcbnew.ToMM
FD = '/nix/store/rf24l1v1pqvnvf31kdy21jgif6micyi4-kicad-footprints-9969403365/share/kicad/footprints'
b = pcbnew.LoadBoard(IN)

# ---------------- netlist
t = ET.parse(NETF)
comps = {}
for c in t.iter('comp'):
    sp = c.find('sheetpath')
    props = {p.get('name'): p.get('value') for p in c.findall('property')}
    xtra = {k: v for k, v in props.items() if k not in ('Sheetname', 'Sheetfile', 'LCSC', 'dnp', 'exclude_from_bom', 'exclude_from_board', 'Description', 'Datasheet') and not k.startswith('ki_')}
    comps[c.get('ref')] = dict(value=c.findtext('value'), fp=c.findtext('footprint'), path=sp.get('tstamps') + c.findtext('tstamps').split()[0],
                               lcsc=props.get('LCSC', ''), dnp='dnp' in props, sheet=sp.get('names'), xtra=xtra)
padnet = {}
for n in t.iter('net'):
    for d in n.iter('node'): padnet[(d.get('ref'), d.get('pin'))] = n.get('name')

def esc(name):
    if name.startswith(('unconnected-(', 'Net-(')):
        i = name.index('(')
        return name[:i + 1] + name[i + 1:].replace('/', '{slash}')
    return name
def netitem(name):
    name = esc(name)
    ni = b.FindNet(name)
    if ni is None:
        ni = pcbnew.NETINFO_ITEM(b, name); b.Add(ni)
    return ni

def load_fp(fpid):
    lib, name = fpid.split(':')
    path = WIP + '/rex.pretty' if lib == 'rex' else FD + '/' + lib + '.pretty'
    f = pcbnew.FootprintLoad(path, name)
    assert f is not None, fpid
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    return f

def setfield(fp, name, val):
    if name in ('Reference', 'Value'):
        (fp.SetReference if name == 'Reference' else fp.SetValue)(val); return
    for f in fp.GetFields():
        if f.GetName() == name:
            f.SetText(val); return
    f = pcbnew.PCB_FIELD(fp, 0, name); f.SetText(val); f.SetVisible(False)
    f.SetLayer(pcbnew.F_Fab); fp.AddField(f) if hasattr(fp, 'AddField') else fp.Add(f)

def apply(fp, ref, c):
    fp.SetReference(ref); fp.SetValue(c['value'])
    fp.SetPath(pcbnew.KIID_PATH(c['path']))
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
removed, replaced, added, updated = [], [], [], []
to_remove = []
for ref, f in fps.items():
    if ref not in comps: to_remove.append(f); removed.append(ref)
oldpos = {}
newfps = {}
for ref, c in comps.items():
    f = fps.get(ref)
    cur = f.GetFPID().GetUniStringLibId() if f else None
    if f is not None and cur == c['fp']:
        apply(f, ref, c); updated.append(ref); continue
    nf = load_fp(c['fp'])
    if f is not None:
        oldpos[ref] = (f.GetPosition(), f.GetOrientationDegrees(), f.IsFlipped())
        to_remove.append(f); replaced.append(ref)
    else:
        added.append(ref)
    b.Add(nf)
    apply(nf, ref, c)
    newfps[ref] = nf

# ---------------- placement
E = b.GetBoardEdgesBoundingBox(); EX0, EY0, EX1, EY1 = mm(E.GetLeft()), mm(E.GetTop()), mm(E.GetRight()), mm(E.GetBottom())
removing = {f.GetReference() + '@' + str(id(f)) for f in to_remove}
rm_ids = {f.m_Uuid.AsString() for f in to_remove}
SHEET13 = {r for r, c in comps.items() if 'ETHERNET' in c['sheet']}
SHEET21 = {r for r, c in comps.items() if 'PERIPHERALS' in c['sheet']}
# re-place the whole Ethernet cluster (old parts too) and every new part
MOVE = set(newfps) | SHEET13 | SHEET21 | {'D1', 'J3', 'R161', 'R92', 'U7'}

def cyard(f):
    side = pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd
    try:
        bb = f.GetCourtyard(side).BBox()
        if bb.GetWidth() > 0: return mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())
    except Exception:
        pass  # no usable courtyard on this footprint: fall back to its bounding box below
    bb = f.GetBoundingBox(False, False); return mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())
def is_tht(f): return any(p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) for p in f.Pads())

TRACKED = set()
_ends = {}
for t in b.GetTracks():
    if t.GetNetCode() <= 0: continue
    pts = [t.GetPosition()] if t.GetClass() == 'PCB_VIA' else [t.GetStart(), t.GetEnd()]
    _ends.setdefault(t.GetNetCode(), []).extend(pts)
for f in b.GetFootprints():
    for pd in f.Pads():
        if any(pd.HitTest(q) for q in _ends.get(pd.GetNetCode(), ())):
            TRACKED.add(f.GetReference()); break
BUMP_BOX = sbox(112.5, 66, 150, 112)   # east Ethernet area: small top-side R/C may be bumped and re-homed
HOME = {}
for f in b.GetFootprints():
    r = f.GetReference()
    if r in MOVE or f.IsFlipped() or f.m_Uuid.AsString() in rm_ids: continue
    if re.match(r'^(R|C|TP)\d+$', r) and r not in TRACKED:
        x0, y0, x1, y1 = cyard(f)
        if (x1 - x0) * (y1 - y0) < 6 and sbox(x0, y0, x1, y1).intersects(BUMP_BOX):
            HOME[r] = (mm(f.GetPosition().x), mm(f.GetPosition().y), f.GetOrientationDegrees())
MOVE |= set(HOME)
obst_top, obst_all = [], []
for f in b.GetFootprints():
    if f.m_Uuid.AsString() in rm_ids or f.GetReference() in MOVE: continue
    r = sbox(*cyard(f))
    if f.IsFlipped(): obst_all.append(r)
    else: obst_top.append(r)
    if is_tht(f): obst_all.append(r)
cu_all = []
obst_bot = [sbox(*cyard(f)) for f in b.GetFootprints() if f.IsFlipped() and f.GetReference() not in MOVE and f.m_Uuid.AsString() not in rm_ids]
placed_bot = []
for tr in b.GetTracks():
    bb = tr.GetBoundingBox(); r = sbox(mm(bb.GetLeft()) - 0.25, mm(bb.GetTop()) - 0.25, mm(bb.GetRight()) + 0.25, mm(bb.GetBottom()) + 0.25)
    if tr.GetClass() == 'PCB_VIA' or tr.GetLayer() == pcbnew.F_Cu: obst_top.append(r)
    if tr.GetClass() == 'PCB_VIA' or tr.GetLayer() == pcbnew.B_Cu: obst_bot.append(r)
    cu_all.append(r)
# keep the DDR routing region and the BGA shadows free of THT
DDR_KEEP = sbox(84, 84, 116, 136)
placed_top, placed_all = [], []
def free(r, tht):
    if r.bounds[0] < EX0 + 0.05 or r.bounds[1] < EY0 + 0.05 or r.bounds[2] > EX1 - 0.05 or r.bounds[3] > EY1 - 0.05: return False
    pool = obst_top + placed_top + obst_all + placed_all
    if tht: pool = pool + cu_all + [DDR_KEEP]
    return not any(r.intersects(o) for o in pool)

def try_at(f, x, y, rot, gap=0.25):
    f.SetOrientationDegrees(rot)
    f.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
    x0, y0, x1, y1 = cyard(f)
    return sbox(x0 - gap, y0 - gap, x1 + gap, y1 + gap)

def place(ref, x, y, rots=(0, 90, 180, 270), step=0.5, rmax=25, gap=0.2, side='F'):
    f = newfps.get(ref) or next(g for g in b.GetFootprints() if g.GetReference() == ref and g.m_Uuid.AsString() not in rm_ids)
    want_b = side == 'B'
    if f.IsFlipped() != want_b: f.Flip(f.GetPosition(), False)
    tht = is_tht(f)
    for rr in [i * step for i in range(int(rmax / step) + 1)]:
        ring = [(0, 0)] if rr == 0 else [(rr * math.cos(a), rr * math.sin(a)) for a in [k * math.pi / max(4, int(rr * 4)) for k in range(2 * max(4, int(rr * 4)))]]
        for dx, dy in ring:
            for rot in rots:
                r = try_at(f, x + dx, y + dy, rot, gap)
                if want_b:
                    ok = not (r.bounds[0] < EX0 + 0.05 or r.bounds[1] < EY0 + 0.05 or r.bounds[2] > EX1 - 0.05 or r.bounds[3] > EY1 - 0.05) and \
                         not any(r.intersects(o) for o in obst_bot + placed_bot + obst_all + placed_all)
                else:
                    ok = free(r, tht)
                if ok:
                    if want_b: placed_bot.append(r)
                    else:
                        (placed_all if tht else placed_top).append(r)
                        if tht: placed_top.append(r)
                    return (round(x + dx, 2), round(y + dy, 2), rot, side)
    raise RuntimeError('no spot for %s near %s,%s' % (ref, x, y))

def edge_place(ref, edge, along, rot, slide=40, inset=0.4):
    """slide a connector along an edge with its courtyard touching the edge (opening outward)"""
    f = newfps.get(ref) or next(g for g in b.GetFootprints() if g.GetReference() == ref and g.m_Uuid.AsString() not in rm_ids)
    tht = is_tht(f)
    f.SetOrientationDegrees(rot); f.SetPosition(pcbnew.VECTOR2I(0, 0))
    x0, y0, x1, y1 = cyard(f)
    for k in range(int(slide / 0.5) + 1):
        for s in (1, -1):
            a = along + s * k * 0.5
            if edge == 'N': x, y = a - (x0 + x1) / 2, EY0 + inset - y0
            elif edge == 'S': x, y = a - (x0 + x1) / 2, EY1 - inset - y1
            elif edge == 'W': x, y = EX0 + inset - x0, a - (y0 + y1) / 2
            else: x, y = EX1 - inset - x1, a - (y0 + y1) / 2
            r = try_at(f, x, y, rot, 0.2)
            if free(r, tht):
                placed_all.append(r) if tht else None; placed_top.append(r)
                return (round(x, 2), round(y, 2), rot, edge)
    a = along
    if edge == 'N': x, y = a - (x0 + x1) / 2, EY0 + inset - y0
    elif edge == 'W': x, y = EX0 + inset - x0, a - (y0 + y1) / 2
    elif edge == 'S': x, y = a - (x0 + x1) / 2, EY1 - inset - y1
    else: x, y = EX1 - inset - x1, a - (y0 + y1) / 2
    r = try_at(f, x, y, rot, 0.2)
    print('DEBUG', ref, 'rot', rot, 'box', [round(v, 2) for v in r.bounds], 'edge', EX0, EY0, EX1, EY1)
    for nm, pool in (('obst_top', obst_top), ('placed_top', placed_top), ('obst_all', obst_all), ('placed_all', placed_all), ('cu_all', cu_all if tht else []), ('ddr', [DDR_KEEP] if tht else [])):
        hits = [o.bounds for o in pool if r.intersects(o)]
        if hits: print('  ', nm, len(hits), [tuple(round(v, 1) for v in h) for h in hits[:4]])
    raise RuntimeError('edge place failed %s' % ref)

def front_rot(ref, edge):
    """rotation that puts the far side of the courtyard (jack opening) toward edge"""
    f = newfps[ref]; best = None
    for rot in (0, 90, 180, 270):
        f.SetOrientationDegrees(rot); f.SetPosition(pcbnew.VECTOR2I(0, 0))
        x0, y0, x1, y1 = cyard(f)
        d = {'N': -y0, 'S': y1, 'W': -x0, 'E': x1}[edge]
        if best is None or d > best[0]: best = (d, rot)
    return best[1]

LOG = {}
import os as _os
LAYOUT = _os.environ.get('LAYOUT', 'east')
def near_eth(r):
    nets = {padnet.get((r, p), '').split('/')[-1] for p in ('1', '2')}
    if any(n.startswith('P1_') for n in nets): return 'p1'
    if any(n.startswith('P2_') for n in nets): return 'p2'
    return 'sw'
if LAYOUT == 'east':
    A = dict(J6=('E', 81), J8=('E', 99), T1=(122, 79), T2=(122, 100), U8=(110, 77), PWR=(118, 104), FB9=(138, 104))
LOG['J6'] = edge_place('J6', A['J6'][0], A['J6'][1], front_rot('J6', A['J6'][0]), slide=3)
LOG['J8'] = edge_place('J8', A['J8'][0], A['J8'][1], front_rot('J8', A['J8'][0]), slide=3)
LOG['T1'] = place('T1', *A['T1'], rots=(0,), rmax=8); print('T1 at', LOG['T1'])
LOG['T2'] = place('T2', *A['T2'], rots=(0, 90), rmax=16)
LOG['U8'] = place('U8', *A['U8'], rots=(0, 90))
for r in ('Y3', 'C175', 'C176', 'R84'): LOG[r] = place(r, *A['U8'], rmax=12)
for r, (hx, hy, hr) in sorted(HOME.items()): LOG[r] = place(r, hx, hy, rots=(hr, (hr + 90) % 360), step=0.25, rmax=40)
LOG['U9'] = place('U9', *A['PWR'], rots=(0, 90))
for r in sorted(r for r in SHEET13 if r not in LOG and r not in ('FB9',)):
    if r.startswith(('C177', 'C178', 'C179', 'FB8')): LOG[r] = place(r, *A['PWR'])
    else:
        k = near_eth(r)
        if k == 'sw': LOG[r] = place(r, *A['U8'], side='B')
        else: LOG[r] = place(r, *(A['T1'] if k == 'p1' else A['T2']))
LOG['FB9'] = place('FB9', *A['FB9'])
LOG['D1'] = place('D1', *A['U8'])
LOG['U7'] = place('U7', 112, 92)
# J3 TC2050 moved off the east edge
LOG['J3'] = edge_place('J3', 'S', 140, 0, slide=30)
for r in ('R161', 'R92'): LOG[r] = place(r, 140, 140)
# motor driver + breakout: south band; RS485 + Qwiic: south edge
LOG['J11'] = edge_place('J11', 'S', 100, 90, slide=20)
LOG['U19'] = place('U19', 100, 140, rots=(0, 90))
LOG['J10'] = edge_place('J10', 'S', 124, front_rot('J10', 'S'), slide=15)
LOG['J9'] = edge_place('J9', 'W', 80, front_rot('J9', 'W'), slide=15)
for r in sorted(r for r in SHEET21 if r not in LOG):
    nets = {padnet.get((r, p), '').split('/')[-1] for p in ('1', '2', '3', '4', '5', '6', '7', '8')}
    if r in ('U20', 'D5') or nets & {'RS485_A', 'RS485_B', 'RS485_DE'}: LOG[r] = place(r, 124, 140)
    elif nets & {'I2C3_SCL', 'I2C3_SDA'}: LOG[r] = place(r, 58, 80)
    else: LOG[r] = place(r, 100, 140)

for f in to_remove: b.Remove(f)
b.Save(OUT)
pg.write_json(OUT + '.json', {'removed': removed, 'replaced': replaced, 'added': added, 'n_updated': len(updated), 'place': LOG},
              indent=1)
print('removed', len(removed), removed)
print('replaced', replaced)
print('added', len(added))
print('updated', len(updated))
for k in ('J6', 'J8', 'T1', 'T2', 'U8', 'U9', 'J11', 'U19', 'J10', 'J9', 'U20'): print(k, LOG.get(k))
