"""Board side of the J11 -> 36-way 0.5 mm FPC change (Hirose FH12A-36S-0.5SH(55), footprint FH12-36S).

usage: kpy.sh motor_board.py prep  PROJECT_DIR NETLIST.xml DY [FRONT]  (in place, on a project copy)
       kpy.sh motor_board.py post  PROJECT_DIR

prep:
  - replaces the J11 footprint (same symbol path, fields from the netlist, pad nets from the netlist)
  - moves U19 north by DY mm and puts J11 at the south edge with pin 2 under U19 pin 15, so the south-side
    group (U19 15..28 -> J11 2..15) drops straight at 0.5 mm pitch
  - adds a temporary footprint keep-out (rule area "kopt-motor-corridor") over the planned bus: the strip between
    U19 and J11, the band north of U19 and the band east of it, leaving a pocket next to the charge-pump pins
  - mid-bus GND pins (U19 25/32/47 <-> J11 12/19/29) get temporary nets MOT_GG25/32/47 so the router lays them
    as guard traces inside the bus; U19 GND pins get stubs into the exposed pad; J11 1/36/MP get GND vias
post:
  - removes the corridor rule area and renames MOT_GG* copper/pads back to GND
"""
import os
import sys
import xml.etree.ElementTree as ET

import pcbnew
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

FD = os.environ['KICAD10_FOOTPRINT_DIR']
LIB, NAME = 'Connector_FFC-FPC', 'Hirose_FH12-36S-0.5SH_1x36-1MP_P0.50mm_Horizontal'
MM, mm = pcbnew.FromMM, pcbnew.ToMM
V = lambda x, y: pcbnew.VECTOR2I(MM(x), MM(y))
GUARD = {'25': '12', '32': '19', '47': '29'}          # U19 GND pin -> J11 pin (bus guard traces)
FRONT = 3.4                                         # connector body front (local +y) -> board edge
EDGE_Y = 150.0


def save(b, path):
    pg.save_board(pcbnew, path, b)


def net(b, name):
    n = b.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(b, name); b.Add(n)
    return n


def pad(fp, num):
    return [p for p in fp.Pads() if p.GetNumber() == num]


def prep(d, netlist, dy, front=FRONT):
    pcb = pg.path(os.path.join(d, 'rex.kicad_pcb'))
    b = pcbnew.LoadBoard(pcb)
    t = ET.parse(pg.path(netlist))
    comp = next(c for c in t.iter('comp') if c.get('ref') == 'J11')
    props = {p.get('name'): p.get('value') for p in comp.findall('property')}
    padnet = {}
    for n in t.iter('net'):
        for nd in n.iter('node'):
            if nd.get('ref') == 'J11':
                padnet[nd.get('pin')] = n.get('name')
    old = b.FindFootprintByReference('J11')
    path = old.GetPath()
    new = pcbnew.FootprintLoad(os.path.join(FD, LIB + '.pretty'), NAME)
    new.SetFPID(pcbnew.LIB_ID(LIB, NAME))
    b.Add(new)
    new.SetReference('J11'); new.SetValue(comp.findtext('value')); new.SetPath(path)
    for k in ('LCSC', 'Note'):
        if props.get(k):
            f = pcbnew.PCB_FIELD(new, 0, k); f.SetText(props[k]); f.SetVisible(False)
            f.SetLayer(pcbnew.F_Fab); new.Add(f)
    sheet = old.GetSheetname(), old.GetSheetfile()
    new.SetSheetname(sheet[0]); new.SetSheetfile(sheet[1])
    b.Delete(old)
    for p in new.Pads():
        n = padnet.get(p.GetNumber())
        if n:
            p.SetNet(net(b, n))
    u = b.FindFootprintByReference('U19')
    u.SetPosition(V(mm(u.GetPosition().x), mm(u.GetPosition().y) - dy))
    p15 = pad(u, '15')[0]
    x15 = mm(p15.GetPosition().x)
    ox = x15 - (-8.75 + 0.5)                       # J11 pad 2 under U19 pad 15
    oy = EDGE_Y - front
    new.SetOrientationDegrees(0)
    new.SetPosition(V(ox, oy))
    cx, cy = mm(u.GetPosition().x), mm(u.GetPosition().y)
    # corridor keep-out (footprints only)
    top = oy - 1.85 - 0.65
    poly = [(cx - 4.3, cy + 4.0), (cx - 4.3, top), (cx + 15.6, top), (cx + 15.6, cy - 10.4), (cx - 2.3, cy - 10.4),
            (cx - 2.3, cy - 4.0), (cx + 4.0, cy - 4.0), (cx + 4.0, cy - 1.7), (cx + 7.2, cy - 1.7), (cx + 7.2, cy + 1.6),
            (cx + 4.0, cy + 1.6), (cx + 4.0, cy + 4.0)]
    z = pcbnew.ZONE(b)
    z.SetIsRuleArea(True); z.SetZoneName('kopt-motor-corridor')
    z.SetDoNotAllowFootprints(True); z.SetDoNotAllowTracks(False); z.SetDoNotAllowVias(False)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowZoneFills(False)
    ls = pcbnew.LSET(); ls.AddLayer(pcbnew.F_Cu); z.SetLayerSet(ls)
    ol = z.Outline(); ol.NewOutline()
    for x, y in poly:
        ol.Append(MM(x), MM(y))
    b.Add(z)
    # guard nets
    for up, jp in GUARD.items():
        g = net(b, 'MOT_GG' + up)
        for p in pad(u, up) + pad(new, jp):
            p.SetNet(g)
    gnd = b.FindNet('GND')
    # U19 GND pins -> exposed pad stubs (EP 5.6 mm square at the centre)
    for num in ('11', '25', '32', '47', '54'):
        p = pad(u, num)[0]
        px, py = mm(p.GetPosition().x), mm(p.GetPosition().y)
        dx, dy_ = cx - px, cy - py
        if abs(dx) > abs(dy_):
            end = (cx - 2.6 if dx > 0 else cx + 2.6, py)
        else:
            end = (px, cy - 2.6 if dy_ > 0 else cy + 2.6)
        tr = pcbnew.PCB_TRACK(b); tr.SetStart(V(px, py)); tr.SetEnd(V(*end)); tr.SetWidth(MM(0.254))
        tr.SetLayer(pcbnew.F_Cu); tr.SetNet(p.GetNet()); b.Add(tr)
    # J11 GND: vias beside pins 1 / 36 (outside the bus) and in the mounting pads
    vd, vdr = 0.889, 0.635
    for num, (ddx, ddy) in (('1', (-0.75, -1.35)), ('36', (1.2, -0.9))):     # outside the bus lanes
        p = pad(new, num)[0]
        px, py = mm(p.GetPosition().x), mm(p.GetPosition().y)
        vx, vy = px + ddx, py + ddy
        tr = pcbnew.PCB_TRACK(b); tr.SetStart(V(px, py)); tr.SetEnd(V(vx, vy)); tr.SetWidth(MM(0.254))
        tr.SetLayer(pcbnew.F_Cu); tr.SetNet(gnd); b.Add(tr)
        v = pcbnew.PCB_VIA(b); v.SetPosition(V(vx, vy)); v.SetWidth(MM(vd)); v.SetDrill(MM(vdr)); v.SetNet(gnd); b.Add(v)
    for p in pad(new, 'MP'):
        v = pcbnew.PCB_VIA(b); v.SetPosition(p.GetPosition()); v.SetWidth(MM(vd)); v.SetDrill(MM(vdr)); v.SetNet(gnd); b.Add(v)
    save(b, pcb)
    print(f'J11 at ({ox:.4f}, {oy:.4f}); U19 at ({cx:.4f}, {cy:.4f}); corridor + guards + GND vias added')


def post(d):
    pcb = pg.path(os.path.join(d, 'rex.kicad_pcb'))
    b = pcbnew.LoadBoard(pcb)
    for z in list(b.Zones()):
        if z.GetIsRuleArea() and z.GetZoneName() == 'kopt-motor-corridor':
            b.Delete(z)
    gnd = b.FindNet('GND')
    n = 0
    for t in b.GetTracks():
        if t.GetNetname().startswith('MOT_GG'):
            t.SetNet(gnd); n += 1
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.GetNetname().startswith('MOT_GG'):
                p.SetNet(gnd)
    for name in [str(k) for k in b.GetNetsByName().keys() if str(k).startswith('MOT_GG')]:
        b.RemoveNative(b.FindNet(name)) if hasattr(b, 'RemoveNative') else None
    save(b, pcb)
    print('post: corridor removed, guard copper renamed to GND:', n)


if __name__ == '__main__':
    if sys.argv[1] == 'prep':
        prep(sys.argv[2], sys.argv[3], float(sys.argv[4]), *(float(x) for x in sys.argv[5:6]))
    else:
        post(sys.argv[2])
