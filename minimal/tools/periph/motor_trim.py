"""Second peripherals pass (2026-11-20):
 - J11 motor breakout trimmed to power-stage pins only (2x18 1.27 mm); SO1/SO2 no-connect
 - 125 MHz RGMII reference option (DNP) on sheet [13] driving ENET_REF_CLK (U1 V22)
Edits the schematic sheets in place in the directory given as argv[1] (normally minimal/).
J11 keeps its symbol UUID so the board footprint path stays valid."""
import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # sch.py / schlib.py helpers (were in a scratch dir)
from sch import parse_top, find, first, unq, prop, R, libpins, sym_pins
from schlib import (SY, lib_block, embed, sym_pins_from_block, symbol_inst, label_txt, noconnect_txt,
                    text_txt, label_angle_for_pin, block_span, fnum)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

D = pg.path(sys.argv[1])
F21 = D + '/[21] - PERIPHERALS.kicad_sch'
F13 = D + '/[13] - ETHERNET PHY-SchDoc.kicad_sch'
GND, V25 = 'P:power:GND', 'P:power:+2V5'

# J11 pinout: VM x2, DRAIN, then half-bridge pairs separated by GND, then shunt sense
J11 = {'1': 'L:MOT_VM', '2': 'L:MOT_VM', '3': 'L:MOT_DRAIN', '4': GND}
pos = 5
for pair in range(4):
    for k in (2 * pair + 1, 2 * pair + 2):
        for sig in ('GH', 'SH', 'GL'):
            J11[str(pos)] = 'L:MOT_%s%d' % (sig, k); pos += 1
    J11[str(pos)] = GND; pos += 1
for sig in ('SP1', 'SN1', 'SP2', 'SN2'):
    J11[str(pos)] = 'L:MOT_' + sig; pos += 1
assert pos == 37 and len(J11) == 36, (pos, len(J11))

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
assert j11 and len(jpos) == 40 and len(so) == 2, (bool(j11), len(jpos), so)
jn, js, je = j11
old_uuid = unq(first(jn, 'uuid')[1])
at = first(jn, 'at'); jx, jy = float(at[1]), float(at[2])
dels = [(js, je)]
for n, s, e in sp:
    if n[0] in ('label', 'global_label', 'no_connect'):
        a = first(n, 'at'); k = (R(a[1]), R(a[2]))
        if k in jpos or k in so.values(): dels.append((s, e))
    if n[0] == 'symbol' and (prop(n, 'Reference') or '').startswith('#'):
        a = first(n, 'at')
        if (R(a[1]), R(a[2])) in jpos: dels.append((s, e))
t = delete_spans(t, dels)
pwr = [max_pwr(t) + 1]
txt, need = place('Connector_Generic:Conn_02x18_Odd_Even', 'J11', 'Motor power-stage breakout 2x18 1.27',
                  'Connector_PinHeader_1.27mm:PinHeader_2x18_P1.27mm_Vertical', jx, jy, J11, path21, pwr, lcsc='C27985218')
i = txt.find('(uuid "'); j = txt.find('"', i + 7)
txt = txt[:i + 7] + old_uuid + txt[j:]                      # keep J11 UUID -> board path unchanged
for (X, Y) in so.values(): txt += noconnect_txt(X / 100, Y / 100)
for libid, blk in need.items(): t = add_libsym(t, libid, blk)
k = t.rfind('\t(embedded_fonts'); t = t[:k] + txt + t[k:]
t = t.replace('with 2x20 power-stage breakout', 'with 2x18 power-stage breakout')
pg.write_text(F21, t)
print('J11 rebuilt at', jx, jy, 'uuid kept', old_uuid)

# ------------------------------------------------------------------ sheet 13: 125 MHz reference option
t = pg.read_text(F13)
if 'ENET_REF125' not in t:
    root, sp = parse_top(t)
    path13 = sheet_path(t)
    ys = [float(first(n, 'at')[2]) for n, s, e in sp if n[0] in ('symbol', 'label', 'global_label', 'text') and first(n, 'at')]
    xs = [float(first(n, 'at')[1]) for n, s, e in sp if n[0] in ('symbol', 'label', 'global_label', 'text') and first(n, 'at')]
    y0 = round((max(ys) + 30.48) / 2.54) * 2.54; x0 = 30.48
    refs = set(re.findall(r'\(property "Reference" "([A-Z]+\d+)"', pg.read_text(F13)))
    allrefs = set()
    for f in os.listdir(D):
        if f.endswith('.kicad_sch'): allrefs |= set(re.findall(r'\(reference "([A-Z]+\d+)"\)', pg.read_text(D + '/' + f)))
    def nxt(p):
        n = max(int(r[len(p):]) for r in allrefs if re.fullmatch(p + r'\d+', r)) + 1
        allrefs.add('%s%d' % (p, n)); return '%s%d' % (p, n)
    pwr = [max(max_pwr(pg.read_text(D + '/' + f)) for f in os.listdir(D) if f.endswith('.kicad_sch')) + 1]
    yref, rref, cref = nxt('Y'), nxt('R'), nxt('C')
    body = text_txt('Option (DNP): 125 MHz 2.5 V CMOS reference into ENET_REF_CLK (U1 V22, NVCC_ENET 2.5 V) for low-jitter RGMII TX clock.\\n'
                    'Default: i.MX6 internal ENET PLL (IOMUXC_GPR1[21]=1). With %s/%s fitted: GPR1[21]=0, clock from pad.' % (yref, rref), x0, y0 - 7.62)
    need = {}
    for libid, ref, val, fp, x, nets, lcsc, note in (
            ('Oscillator:ASE-xxxMHz', yref, '125MHz 2.5V SG-8018CG', 'Oscillator:Oscillator_SMD_SeikoEpson_SG8002CE-4Pin_3.2x2.5mm',
             x0 + 20.32, {'1': V25, '2': GND, '3': 'L:ENET_REF125', '4': V25}, 'C390515', 'Epson SG-8018CG X1G0055910055 programmed 125 MHz, 1.8-3.3 V'),
            ('Device:R', rref, '22R', 'Resistor_SMD:R_0402_1005Metric', x0 + 50.8, {'1': 'L:ENET_REF125', '2': 'G:ENET_REF_CLK'}, 'C25092', 'series term; fit to use external 125 MHz'),
            ('Device:C', cref, '100n', 'Capacitor_SMD:C_0402_1005Metric', x0 + 71.12, {'1': V25, '2': GND}, 'C1525', 'XO decoupling')):
        s_, n_ = place(libid, ref, val, fp, x, y0 + 10.16, nets, path13, pwr, lcsc=lcsc, dnp=True, extra={'Note': note})
        body += s_; need.update(n_)
    for libid, blk in need.items(): t = add_libsym(t, libid, blk)
    k = t.rfind('\t(embedded_fonts'); t = t[:k] + body + t[k:]
    pg.write_text(F13, t)
    print('sheet13 option added', yref, rref, cref)
