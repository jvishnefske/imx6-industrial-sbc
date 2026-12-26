"""Motor breakout J11 -> 36-way 0.5 mm FPC (Hirose FH12A-36S-0.5SH(55), LCSC C598000), pinout in DRV8718 pin order.

The connector pitch equals the QFN pitch (0.5 mm) and the pins follow U19's perimeter order (15..53), so the
south-side group drops straight into the connector and the east/north groups wrap round the east side as one
planar parallel bus (no crossings, one layer). GND pins at both ends and wherever the chip has a GND pin in the
sequence (25, 32, 47) act as return/guard lines between half-bridge groups. Mounting pads -> GND.
Edits sheet [21] in place (argv[1] = minimal/). J11 keeps its symbol UUID so the board path stays valid."""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sch import parse_top, find, first, unq, prop, R, libpins, sym_pins
from schlib import (SY, lib_block, embed, sym_pins_from_block, symbol_inst, label_txt, noconnect_txt,
                    text_txt, label_angle_for_pin, block_span, fnum)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

D = pg.path(sys.argv[1])
F21 = D + '/[21] - PERIPHERALS.kicad_sch'
F13 = D + '/[13] - ETHERNET PHY-SchDoc.kicad_sch'
GND, V25 = 'P:power:GND', 'P:power:+2V5'

# U19 pin -> net for the motor-side pins, in perimeter order (south W->E, east S->N, north E->W)
CHIP = [(15, 'SP1'), (16, 'SN1'), (17, 'SP2'), (18, 'SN2'), (19, 'GL1'), (20, 'SH1'), (21, 'GH1'), (22, 'GH2'),
        (23, 'SH2'), (24, 'GL2'), (25, 'GND'), (26, 'GL3'), (27, 'SH3'), (28, 'GH3'), (29, 'GH4'), (30, 'SH4'),
        (31, 'GL4'), (32, 'GND'), (38, 'VM'), (38, 'VM'), (39, 'DRAIN'), (41, 'GL5'), (42, 'SH5'), (43, 'GH5'),
        (44, 'GH6'), (45, 'SH6'), (46, 'GL6'), (47, 'GND'), (48, 'GL7'), (49, 'SH7'), (50, 'GH7'), (51, 'GH8'),
        (52, 'SH8'), (53, 'GL8')]
SEQ = ['GND'] + [s for _, s in CHIP] + ['GND']
J11 = {str(i + 1): (GND if s == 'GND' else 'L:MOT_' + s) for i, s in enumerate(SEQ)}
J11['MP'] = GND
assert len(SEQ) == 36 and sorted(set(SEQ) - {'GND', 'VM', 'DRAIN'}) == sorted(
    ['%s%d' % (g, k) for g in ('GH', 'SH', 'GL') for k in range(1, 9)] + ['SP1', 'SN1', 'SP2', 'SN2'])

def lib(libid):
    lb, name = libid.split(':')
    blk = embed(lib_block(SY + lb + '.kicad_sym', name), libid)
    return blk, sym_pins_from_block(blk)

def add_libsym(t, libid, blk):
    if '(symbol "%s"' % libid in t: return t
    i = t.find('\t(lib_symbols\n') + len('\t(lib_symbols\n')
    return t[:i] + '\t\t' + blk.replace('\n', '\n\t') + '\n' + t[i:]

def sheet_path(t):
    m = re.search(r'\(instances\s*\(project "rex"\s*\(path "([^"]+)"', t)
    return m.group(1)

def max_pwr(t):
    return max([int(x) for x in re.findall(r'"#PWR0?(\d+)"', t)] + [0])

def place(libid, ref, value, fp, x, y, nets, path, pwr, lcsc=None, dnp=False, extra=None):
    """symbol + a label / power symbol / no-connect at every pin (rot 0)"""
    blk, pins = lib(libid)
    out = [symbol_inst(libid, ref, value, fp, x, y, [p[0] for p in pins], path, lcsc=lcsc, dnp=dnp, extra=extra)]
    need = {libid: blk}
    for num, px, py, ang in pins:
        X, Y = x + px, y - py
        net = nets[num]
        if net == 'NC': out.append(noconnect_txt(X, Y))
        elif net.startswith('P:'):
            plib = net[2:]; pblk, ppins = lib(plib); need[plib] = pblk
            out.append(symbol_inst(plib, '#PWR0%d' % pwr[0], plib.split(':')[1], '', X, Y, [ppins[0][0]], path, inbom=False)); pwr[0] += 1
        elif net.startswith('G:'): out.append(label_txt('global_label', net[2:], X, Y, label_angle_for_pin(ang)))
        else: out.append(label_txt('label', net[2:], X, Y, label_angle_for_pin(ang)))
    return ''.join(out), need

def delete_spans(t, spans):
    for s, e in sorted(set(spans), reverse=True):
        while s > 0 and t[s - 1] == '\t': s -= 1
        if t[e:e + 1] == '\n': e += 1
        t = t[:s] + t[e:]
    return t

# ------------------------------------------------------------------ sheet 21: J11 + SO1/SO2
t = pg.read_text(F21)
root, sp = parse_top(t)
lp = libpins(root)
path21 = sheet_path(t)
j11 = None; jpos = set(); so = {}
for n, s, e in sp:
    if n[0] == 'symbol' and prop(n, 'Reference') == 'J11':
        j11 = (n, s, e)
        for num, p in sym_pins(n, lp, 0): jpos.add(p)
    if n[0] == 'symbol' and prop(n, 'Reference') == 'U19':
        for num, p in sym_pins(n, lp, 0):
            if num in ('12', '13'): so[num] = p
assert j11 and len(jpos) == 36, (bool(j11), len(jpos))
jn, js, je = j11
old_uuid = unq(first(jn, 'uuid')[1])
at = first(jn, 'at'); jx, jy = float(at[1]), float(at[2])
dels = [(js, je)]
for n, s, e in sp:
    if n[0] in ('label', 'global_label', 'no_connect'):
        a = first(n, 'at'); k = (R(a[1]), R(a[2]))
        if k in jpos: dels.append((s, e))
    if n[0] == 'symbol' and (prop(n, 'Reference') or '').startswith('#'):
        a = first(n, 'at')
        if (R(a[1]), R(a[2])) in jpos: dels.append((s, e))
t = delete_spans(t, dels)
pwr = [max_pwr(t) + 1]
txt, need = place('Connector_Generic_MountingPin:Conn_01x36_MountingPin', 'J11', 'FH12A-36S-0.5SH(55)',
                  'Connector_FFC-FPC:Hirose_FH12-36S-0.5SH_1x36-1MP_P0.50mm_Horizontal', jx, jy, J11, path21, pwr,
                  lcsc='C598000', extra={'Note': 'Motor power-stage FPC, 0.5 mm, pinout = DRV8718 pin order 15..53'})
i = txt.find('(uuid "'); j = txt.find('"', i + 7)
txt = txt[:i + 7] + old_uuid + txt[j:]                      # keep J11 UUID -> board path unchanged
for libid, blk in need.items(): t = add_libsym(t, libid, blk)
k = t.rfind('\t(embedded_fonts'); t = t[:k] + txt + t[k:]
t = t.replace('with 2x18 power-stage breakout', 'with 36-way 0.5 mm FPC power-stage breakout')
pg.write_text(F21, t)
print('J11 rebuilt at', jx, jy, 'uuid kept', old_uuid)

