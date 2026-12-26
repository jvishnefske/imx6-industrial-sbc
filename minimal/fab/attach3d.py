#!/usr/bin/env python3
"""attach3d.py [BOARD_DIR] [EASYEDA_LIB]  (plain python3, no pcbnew; rewrites BOARD_DIR/rex.kicad_pcb in place)

Attach the LCSC/EasyEDA 3D models in rex.3dshapes/ (STEP + WRL, fetched via easyeda2kicad from the lceda.cn mirror,
commit e252f6f) to the board footprints that have no stock KiCad model. The EasyEDA footprint of each part
(fab/easyeda_ref/*.kicad_mod, model offset/rotation as EasyEDA exported it) is aligned to ours by matching pad sets:
best of 4 rotations of the EasyEDA pad centres around their centroid onto our centroid (symmetric mean nearest-pad
squared distance = "fit", mm^2); EasyEDA's model offset is carried through that rotation + translation. The model is
written in footprint-local coordinates, so moving/rotating the footprint keeps it attached. Idempotent (an existing
model block of a matched footprint is replaced). Also fixes U2's stock DDR3 BGA model path (KiCad 10 .stpZ).
Defaults: BOARD_DIR = this script's parent dir (minimal/), EASYEDA_LIB = fab/easyeda_ref.
"""
import os
import re, sys, math
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
import pathguard as pg
HERE = os.path.dirname(os.path.abspath(__file__))
P = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(HERE)
LIB = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, 'easyeda_ref')
B = P + '/rex.kicad_pcb'
s = pg.read_text(B)
EASY = {
  'rex:HR911130A': ('RJ45-TH_HR911130A', 'RJ45-TH_HR911130A.step'),
  'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12': ('USB-C_SMD-TYPE-C-31-M-12_1', 'USB-C_SMD-TYPE-C-31-M-12_1.step'),
  'Connector_Card:microSD_HC_Molex_104031-0811': ('SIM-SMD_8P-1040310811', 'SIM-SMD_8P-1040310811.step'),
  'Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A': ('SW-SMD_4P-L5.1-W5.1-P3.70-LS6.5-TL_H1.5', 'SW-SMD_4P-L5.1-W5.1-P3.70-LS6.5-TL_H1.5.step'),
  'rex:QFN-76-1EP_9x9mm_P0.4mm_EP6.3x6.3mm': ('QFN-76_L9.0-W9.0-P0.40-TL-EP6.4', 'QFN-76_L9.0-W9.0-P0.40-TL-EP6.4.step'),
}
# Footprint-local (y down) model corrections, mm, checked against the stock F.Fab outline with the WRL bounding box
# (units 2.54 mm): the easyeda2kicad offset of the HRO TYPE-C-31-M-12 model puts the shell front 1.62 mm behind the
# F.Fab front (and its pins 1 mm behind the pads); +1.62 puts the shell front on the F.Fab front and the pins on the pads.
FAB_FIX = {'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12': (0.0, 1.62)}
PAD = r'\(pad "?[^"\s]*"? \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+)'
def pads(txt): return [(float(a), float(b)) for a, b in re.findall(PAD, txt)]
def easy(name):
    t = pg.read_text(f'{LIB}/{name}.kicad_mod')
    m = re.search(r'\(offset \(xyz ([-\d.]+) ([-\d.]+) ([-\d.]+)\)\).*?\(rotate \(xyz [-\d.]+ [-\d.]+ ([-\d.]+)\)\)', t, re.S)
    return pads(t), tuple(float(x) for x in m.groups())
def cen(ps): return (sum(p[0] for p in ps)/len(ps), sum(p[1] for p in ps)/len(ps))
def rot(p, a):
    c, s_ = math.cos(math.radians(a)), math.sin(math.radians(a)); return (p[0]*c - p[1]*s_, p[0]*s_ + p[1]*c)
def cost(A, Bp): return sum(min((a[0]-b[0])**2+(a[1]-b[1])**2 for b in Bp) for a in A)/len(A)
log = []
def fix(m):
    fp, body = m.group(1), m.group(0)
    if fp not in EASY: return body
    ename, model = EASY[fp]
    ep, (ox, oy, oz, orz) = easy(ename)
    ours = pads(body)
    co, ce = cen(ours), cen(ep)
    best = None
    for a in (0, 90, 180, 270):
        e2 = [rot((p[0]-ce[0], p[1]-ce[1]), a) for p in ep]; e2 = [(x+co[0], y+co[1]) for x, y in e2]
        c = cost(e2, ours) + cost(ours, e2)
        if best is None or c < best[0]: best = (c, a)
    c, a = best
    d = rot((-ce[0], -ce[1]), a); tx, ty = co[0] + d[0], co[1] + d[1]
    mo = rot((ox, -oy), a)
    fx, fy = tx + mo[0], ty + mo[1]
    cx_, cy_ = FAB_FIX.get(fp, (0.0, 0.0)); fx += cx_; fy += cy_
    rz = (orz - a) % 360
    ref = re.search(r'\(property "Reference" "([^"]+)"', body).group(1)
    log.append(f'{ref:4} {fp.split(":")[1][:40]:40} pads {len(ours)}/{len(ep)} rot {a:3} fit {c:.3f} mm2  offset ({fx:.3f}, {-fy:.3f}, {oz:.3f}) rz {rz:.0f}')
    body = re.sub(r'\n\t\t\(model "[^"]*".*?\n\t\t\)', '', body, flags=re.S)
    mod = (f'\n\t\t(model "${{KIPRJMOD}}/rex.3dshapes/{model}"\n\t\t\t(offset\n\t\t\t\t(xyz {fx:.4f} {-fy:.4f} {oz:.4f})\n\t\t\t)'
           f'\n\t\t\t(scale\n\t\t\t\t(xyz 1 1 1)\n\t\t\t)\n\t\t\t(rotate\n\t\t\t\t(xyz 0 0 {rz:.0f})\n\t\t\t)\n\t\t)')
    return body[:-len('\n\t)\n')] + mod + '\n\t)\n'
# Stock KiCad models for footprints whose model path is broken in the installed packages3d (library/3D version skew,
# renamed files, old ${KISYS3DMOD} .step paths) or that have none; footprint-local, offset 0. None = drop the model
# (bare pads: test points). Substitutes are same-body packages (pads checked against ours).
K10 = '${KICAD10_3DMODEL_DIR}/'
STOCK = {
  'rex:SOT323': (K10 + 'Package_TO_SOT_SMD.3dshapes/SOT-323_SC-70.stpZ', 0),          # pads = stock SOT-323 (-0.95/+0.95)
  'Package_SO:TI_SO-PowerPAD-8_ThermalVias': (K10 + 'Package_SO.3dshapes/HTSOP-8-1EP_3.9x4.9mm_P1.27mm.stpZ', 0),
  'Package_SON:WSON-8-1EP_6x5mm_P1.27mm_EP3.4x4mm': (K10 + 'Package_SON.3dshapes/WSON-8-1EP_6x5mm_P1.27mm_EP3.4x4.3mm.stpZ', 0),
  'Oscillator:Oscillator_SMD_SeikoEpson_SG8002CE-4Pin_3.2x2.5mm': (K10 + 'Crystal.3dshapes/Crystal_SMD_3225-4Pin_3.2x2.5mm.stpZ', 0),
  'rex:CRYSTAL': (K10 + 'Crystal.3dshapes/Crystal_SMD_5032-2Pin_5.0x3.2mm.stpZ', 0),   # 24 MHz 5032, pads +-2.15
  'rex:inductor2': (K10 + 'Inductor_SMD.3dshapes/L_Sunlord_SWPA4020S.stpZ', 0),       # VLCF4020 4x4 mm body
  'rex:TestPoint_25mil': (None, 0),                                                     # bare pad (was ./wrlshp/..., missing)
}
def stock(m):
    fp, body = m.group(1), m.group(0)
    if fp not in STOCK: return body
    path, rz = STOCK[fp]
    body = re.sub(r'\n\t\t\(model "[^"]*".*?\n\t\t\)', '', body, flags=re.S)
    ref = re.search(r'\(property "Reference" "([^"]+)"', body).group(1)
    log.append(f'{ref:4} {fp.split(":")[1][:40]:40} stock -> {path.split("/")[-1] if path else "(no model)"}')
    if path is None: return body
    mod = (f'\n\t\t(model "{path}"\n\t\t\t(offset\n\t\t\t\t(xyz 0 0 0)\n\t\t\t)'
           f'\n\t\t\t(scale\n\t\t\t\t(xyz 1 1 1)\n\t\t\t)\n\t\t\t(rotate\n\t\t\t\t(xyz 0 0 {rz})\n\t\t\t)\n\t\t)')
    return body[:-len('\n\t)\n')] + mod + '\n\t)\n'
s = re.sub(r'\(footprint "([^"]+)".*?\n\t\)\n', fix, s, flags=re.S)
s = re.sub(r'\(footprint "([^"]+)".*?\n\t\)\n', stock, s, flags=re.S)
s = s.replace('${KISYS3DMOD}/Package_BGA.3dshapes/BGA-96_9.0x13.0mm_Layout2x3x16_P0.8mm.step', '${KICAD10_3DMODEL_DIR}/Package_BGA.3dshapes/BGA-96_9.0x13.0mm_Layout2x3x16_P0.8mm.stpZ')
pg.write_text(B, s)
print('\n'.join(log))
