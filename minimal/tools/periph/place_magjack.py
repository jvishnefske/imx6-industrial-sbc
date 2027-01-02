"""MagJack swap, board side (2026-11-21). Applies the [13] schematic change (magjack.py) to the board like F8:
drops T1/T2, the Bob-Smith R/C and 6 CT caps, swaps J6/J8 to rex:HR911130A, renames P<n>_TCTA -> P<n>_TCT,
syncs every field/net from the netlist. Then places the jacks flush with the north edge and, per candidate,
optionally pulls the KSZ9893 cluster north into the freed transformer area (rigid shift, colliding small
parts re-homed by spiral search). Nothing with copper routed to it moves; U1/U2 stay.
usage: kpy_geo.sh place_magjack.py in.kicad_pcb netlist.xml out.kicad_pcb CAND   (CAND: A B C D ..., see CANDS)
prints a JSON metrics line: overlaps, moved, MDI/RGMII airwire (MST) lengths"""
import sys, math, json, re
import xml.etree.ElementTree as ET
import pcbnew, gc
gc.disable()
KEEP = []   # removed SWIG objects: hold refs so Python never frees board-owned memory

IN, NETF, OUT, CAND = sys.argv[1:5]
MM = pcbnew.FromMM; mm = pcbnew.ToMM
REXP = '/home/j/Documents/Kicad/imx6-openrex-kicad-port/minimal/rex.pretty'
b = pcbnew.LoadBoard(IN)
E = b.GetBoardEdgesBoundingBox(); EX0, EY0, EX1, EY1 = mm(E.GetLeft()), mm(E.GetTop()), mm(E.GetRight()), mm(E.GetBottom())

# ------------------------------------------------------------ netlist -> board (F8 equivalent for this change)
t = ET.parse(NETF)
comps, padnet = {}, {}
for c in t.iter('comp'):
    sp = c.find('sheetpath')
    comps[c.get('ref')] = dict(value=c.findtext('value'), fp=c.findtext('footprint'), sheet=sp.get('names'),
                               path=sp.get('tstamps') + c.findtext('tstamps').split()[0],
                               fields={f.get('name'): (f.text or '') for f in c.iter('field')})
for n in t.iter('net'):
    for d in n.iter('node'): padnet[(d.get('ref'), d.get('pin'))] = n.get('name')
def esc(s): return s[:s.index('(') + 1] + s[s.index('(') + 1:].replace('/', '{slash}') if s.startswith(('unconnected-(', 'Net-(')) else s
def netitem(name):
    ni = b.FindNet(esc(name))
    if ni is None: ni = pcbnew.NETINFO_ITEM(b, esc(name)); b.Add(ni)
    return ni
def sync(fp, ref):
    c = comps[ref]
    fp.SetReference(ref); fp.SetValue(c['value']); fp.SetPath(pcbnew.KIID_PATH(c['path']))
    have = {f.GetName(): f for f in fp.GetFields()}
    for k, v in c['fields'].items():
        if k in ('Reference', 'Value', 'Footprint'): continue
        if k in have: have[k].SetText(v)
        else:
            f = pcbnew.PCB_FIELD(fp, 0, k); f.SetText(v); f.SetVisible(False); f.SetLayer(pcbnew.F_Fab); fp.Add(f)
    for p in fp.Pads():
        if not p.GetNumber(): continue
        n = padnet.get((ref, p.GetNumber()))
        if n is None: p.SetNetCode(0)
        else: p.SetNet(netitem(n))

fps = {f.GetReference(): f for f in b.GetFootprints()}
gone = sorted(r for r in fps if r not in comps)
for r in gone:
    KEEP.append(fps.pop(r)); b.Remove(KEEP[-1])
for ref in ('J6', 'J8'):
    old = fps[ref]
    nf = pcbnew.FootprintLoad(REXP, 'HR911130A'); nf.SetFPID(pcbnew.LIB_ID('rex', 'HR911130A'))
    b.Add(nf); KEEP.append(old); b.Remove(old); fps[ref] = nf
    sync(nf, ref)
for ref in ('C268', 'C273'): sync(fps[ref], ref)
for n in ('/ETHERNET_PHY/P1_TCTA', '/ETHERNET_PHY/P2_TCTA') + tuple('/ETHERNET_PHY/P%d_%s' % (p, s) for p in (1, 2) for s in
          ['BS', 'TCTB', 'TCTC', 'TCTD'] + ['MCT' + x for x in 'ABCD'] + ['MX%s_%s' % (x, q) for x in 'ABCD' for q in 'PN']):
    ni = b.FindNet(n)
    if ni is not None: KEEP.append(ni); b.Remove(ni)

# ------------------------------------------------------------ geometry helpers
def cyard(f):
    try:
        bb = f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd).BBox()
        if bb.GetWidth() > 0: return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
    except Exception:
        pass  # no usable courtyard on this footprint: fall back to its bounding box below
    bb = f.GetBoundingBox(False, False); return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
def hit(a, c, g=0.0): return a[0] < c[2] + g and c[0] < a[2] + g and a[1] < c[3] + g and c[1] < a[3] + g
def is_tht(f): return any(p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) for p in f.Pads())
def setpos(f, x, y, rot=None):
    if rot is not None: f.SetOrientationDegrees(rot)
    f.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
def pos(f): p = f.GetPosition(); return mm(p.x), mm(p.y)

TRACKED = set()
ends = {}
for tr in b.GetTracks():
    pts = [tr.GetPosition()] if tr.GetClass() == 'PCB_VIA' else [tr.GetStart(), tr.GetEnd()]
    ends.setdefault(tr.GetNetCode(), []).extend(pts)
for f in b.GetFootprints():
    if any(pd.HitTest(q) for pd in f.Pads() for q in ends.get(pd.GetNetCode(), ())): TRACKED.add(f.GetReference())
TRK = []
for tr in b.GetTracks():
    bb = tr.GetBoundingBox(); TRK.append((mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())))

# ------------------------------------------------------------ candidates
# jack x (footprint origin = post centre line); front fab at local y=-10.92 -> flush with the north edge
JY = EY0 + 10.92
CANDS = {
    'A': dict(j6=113.65, j8=133.45, dy=0),      # jacks where the old ones sat, switch cluster stays
    'B': dict(j6=113.65, j8=133.45, dy=-12),    # same jacks, switch cluster pulled north into the T1/T2 area
    'C': dict(j6=115.40, j8=134.00, dy=0),      # jacks packed east toward U8
    'D': dict(j6=115.40, j8=134.00, dy=-12),
    'E': dict(j6=115.40, j8=134.00, dy=-8),
    'F': dict(j6=115.40, j8=134.00, dy=-14),
    'G': dict(j6=113.65, j8=133.45, dy=-14),
}
cd = CANDS[CAND]
setpos(fps['J6'], cd['j6'], JY, 0); setpos(fps['J8'], cd['j8'], JY, 0)

SHEET13 = {r for r, c in comps.items() if c['sheet'].startswith('/ETHERNET_PHY') and r in fps} - {'J6', 'J8'}
moved = {}
if cd['dy']:
    # rigid shift of the switch cluster (everything on [13] at/after the old transformer rows)
    CL = [r for r in SHEET13 if pos(fps[r])[1] > 86 and r not in TRACKED and not fps[r].IsFlipped()
          and r not in ('Y4', 'R255', 'C288')]   # 125 MHz option feeds U1 ENET_REF_CLK: stays by the CPU
    for r in CL:
        x, y = pos(fps[r]); setpos(fps[r], x, y + cd['dy']); moved[r] = 'shift'

# re-home: small, untracked, top-side parts whose courtyard now overlaps something (jacks/shifted cluster first)
def boxes(skip):
    out = []
    for f in b.GetFootprints():
        if f.GetReference() in skip or f.IsFlipped(): continue
        out.append((f.GetReference(), cyard(f), is_tht(f)))
    return out
def overlaps():
    L = [(f.GetReference(), cyard(f), f) for f in b.GetFootprints() if not f.IsFlipped()]
    res = []
    for i in range(len(L)):
        for j in range(i + 1, len(L)):
            if hit(L[i][1], L[j][1]): res.append((L[i][0], L[j][0]))
    return res
def inside(c): return c[0] >= EX0 + 0.05 and c[1] >= EY0 - 0.6 and c[2] <= EX1 - 0.05 and c[3] <= EY1 - 0.05
BIG = {'J6', 'J8', 'U8', 'U9', 'Y3', 'MH2', 'FID3', 'L6', 'U1', 'U2'}
def movable(r): return r not in BIG and r not in TRACKED and re.match(r'^(R|C|FB|TP|D)\d+$', r) and not fps[r].IsFlipped()
def spiral(f, x0, y0, rot0):
    others = [(r, c) for r, c, th in boxes({f.GetReference()})]
    tht_f = is_tht(f)
    for k in range(0, 160):
        rr = k * 0.25
        nang = max(1, int(rr * 6))
        for a in range(nang):
            ang = 2 * math.pi * a / nang
            for rot in (rot0, (rot0 + 90) % 360):
                setpos(f, x0 + rr * math.cos(ang), y0 + rr * math.sin(ang), rot)
                c = cyard(f)
                if not inside(c): continue
                if any(hit(c, o, 0.1) for _, o in others): continue
                if tht_f and any(hit(c, tb) for tb in TRK): continue
                return True
    return False
for _ in range(6):
    ov = overlaps()
    if not ov: break
    for a, c in ov:
        for r in (a, c):
            if movable(r):
                # move the one that is not part of the anchor set (jacks, shifted big parts)
                other = c if r == a else a
                if movable(other) and r in moved and other not in moved: continue
                f = fps[r]; x, y = pos(f)
                if spiral(f, x, y, f.GetOrientationDegrees()): moved[r] = moved.get(r, '') + '+rehome'
                break

# ------------------------------------------------------------ metrics
def mst(pts):
    if len(pts) < 2: return 0.0
    inn = [pts[0]]; rest = pts[1:]; tot = 0.0
    while rest:
        d, k = min((min(math.dist(p, q) for q in inn), i) for i, p in enumerate(rest))
        tot += d; inn.append(rest.pop(k))
    return tot
netpads = {}
for f in b.GetFootprints():
    for p in f.Pads():
        if p.GetNetCode() > 0: netpads.setdefault(p.GetNetname(), []).append((mm(p.GetPosition().x), mm(p.GetPosition().y)))
mdi = sum(mst(v) for k, v in netpads.items() if re.search(r'/P[12]_TRX[A-D]_[PN]$', k))
rg = sum(mst(v) for k, v in netpads.items() if re.search(r'RGMII_(TX|RX)', k))
eth_all = sum(mst(v) for k, v in netpads.items() if k.startswith('/ETHERNET_PHY/') or 'RGMII' in k)
jtht_on_trk = sum(1 for r in ('J6', 'J8') for tb in TRK if hit(cyard(fps[r]), tb))
ov = overlaps()
m = dict(cand=CAND, overlaps=len(ov), ov=ov[:8], moved=len(moved), moved_list=sorted(moved), mdi_mm=round(mdi, 1), rgmii_mm=round(rg, 1),
         eth_total_mm=round(eth_all, 1), jack_on_track=jtht_on_trk, removed=gone,
         J6=[round(v, 2) for v in pos(fps['J6'])], J8=[round(v, 2) for v in pos(fps['J8'])], U8=[round(v, 2) for v in pos(fps['U8'])])
b.Save(OUT)
print('METRICS', json.dumps(m))
