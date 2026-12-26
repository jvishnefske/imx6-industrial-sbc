"""Replace the DRV8718S-Q1 gate driver (+ external FET board on J11) by an integrated 6-half-bridge driver.

  U19  DRV8906-Q1 (TI, HTSSOP-24 PWP, LCSC C1858362): 6 half-bridges, 4.5-32 V (12 V here, +VIN), 1 A RMS per
       output, SPI (ECSPI1), PWM generated on-chip over SPI, nSLEEP, open-drain nFAULT. No analog current output.
  J11  Molex Pico-Lock 504050-0691 (1.5 mm, 6-way, latching, SMT side entry, 3 A/contact, LCSC C563981):
       OUT1, OUT5, OUT6, OUT4, OUT3, OUT2 = U19's perimeter order, so the six outputs route planar and parallel.
  Current sensing (nice to have; the i.MX6 has no ADC): INA226 I2C power monitor on I2C3 at 0x41 (A1=GND, A0=VS),
       10 mOhm 2512 shunt (R251, LCSC C1518135) between +VIN and MOT_VM, ALERT -> i.MX6 pad R24 (was MOT_BRAKE).
  Removed: charge-pump / VCP caps C279 C280 C281, DRAIN 0R R252, AREF cap C287. MOT_PWM1..4 i.MX6 pads become
  no-connects (PWM is internal). MOT_DRVOFF is renamed MOT_nFAULT (pull-up R254 stays), MOT_BRAKE -> MOT_ALERT.
  Net classes added to rex.kicad_pro (additive JSON edit): MOTOR_OUT and MOTOR_VM, 0.4 mm / 0.15 mm (pin exits);
  runs are widened afterwards by widen.py where clearance allows (VM up to 1.0 mm).

usage: python3 motor_hbridge.py MINIMAL_DIR      (edits the sheets, imx6rex.kicad_sym and rex.kicad_pro in place)
U19 and J11 keep their symbol UUIDs so their board footprints keep their paths.
"""
import json
import os
import re
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sch import parse_top, first, unq, prop, R, libpins, sym_pins
from schlib import (SY, lib_block, block_span, embed, sym_pins_from_block, symbol_inst, label_txt, noconnect_txt, text_txt,
                    label_angle_for_pin)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

D = pg.path(sys.argv[1])
F21 = D + '/[21] - PERIPHERALS.kicad_sch'
LIBF = D + '/imx6rex.kicad_sym'
GND, V33, VIN = 'P:power:GND', 'P:power:+3V3', 'P:rex:+VIN'
FP_R = 'Resistor_SMD:R_0402_1005Metric'; FP_C4 = 'Capacitor_SMD:C_0402_1005Metric'

# ------------------------------------------------------------------ DRV8906-Q1 symbol (project library)
PINS = {  # number: (name, type, side, slot)
    '16': ('VM', 'power_in', 'L', 0), '21': ('VM', 'power_in', 'L', 1), '6': ('VDD', 'power_in', 'L', 3),
    '8': ('nSLEEP', 'input', 'L', 5), '19': ('nSCS', 'input', 'L', 7), '20': ('SCLK', 'input', 'L', 8),
    '5': ('SDI', 'input', 'L', 9), '7': ('SDO', 'output', 'L', 10), '12': ('nFAULT', 'open_collector', 'L', 12),
    '2': ('OUT1', 'output', 'R', 0), '23': ('OUT2', 'output', 'R', 1), '14': ('OUT3', 'output', 'R', 2),
    '11': ('OUT4', 'output', 'R', 3), '3': ('OUT5', 'output', 'R', 4), '10': ('OUT6', 'output', 'R', 5),
    '4': ('NC', 'no_connect', 'R', 7), '9': ('NC', 'no_connect', 'R', 8), '15': ('NC', 'no_connect', 'R', 9),
    '17': ('NC', 'no_connect', 'R', 10), '18': ('NC', 'no_connect', 'R', 11), '22': ('NC', 'no_connect', 'R', 12),
    '1': ('GND', 'power_in', 'B', 0), '13': ('GND', 'power_in', 'B', 1), '24': ('GND', 'power_in', 'B', 2),
    '25': ('EP', 'power_in', 'B', 3),
}


def sym_def():
    W, Hh = 10.16, 17.78
    pins = []
    for num, (name, typ, side, slot) in PINS.items():
        if side == 'L':
            x, y, ang = -W - 2.54, Hh - 2.54 - 2.54 * slot, 0
        elif side == 'R':
            x, y, ang = W + 2.54, Hh - 2.54 - 2.54 * slot, 180
        else:
            x, y, ang = -3.81 + 2.54 * slot, -Hh - 2.54, 90
        pins.append(f'''\t\t\t(pin {typ} line
\t\t\t\t(at {x:g} {y:g} {ang})
\t\t\t\t(length 2.54)
\t\t\t\t(name "{name}" (effects (font (size 1.27 1.27))))
\t\t\t\t(number "{num}" (effects (font (size 1.27 1.27))))
\t\t\t)
''')
    return f'''\t(symbol "DRV8906-Q1"
\t\t(pin_names (offset 1.016))
\t\t(exclude_from_sim no)
\t\t(in_bom yes)
\t\t(on_board yes)
\t\t(property "Reference" "U" (at 0 {Hh + 1.27:g} 0) (effects (font (size 1.27 1.27))))
\t\t(property "Value" "DRV8906-Q1" (at 0 {-Hh - 5.08:g} 0) (effects (font (size 1.27 1.27))))
\t\t(property "Footprint" "Package_SO:HTSSOP-24-1EP_4.4x7.8mm_P0.65mm_EP3.4x7.8mm_Mask2.4x4.68mm_ThermalVias" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
\t\t(property "Datasheet" "https://www.ti.com/lit/gpn/drv8906-q1" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
\t\t(property "Description" "6 half-bridge motor driver, 4.5-32 V, 1 A RMS per output, SPI, PWM generators, OCP/OLD diagnostics" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))
\t\t(symbol "DRV8906-Q1_0_1"
\t\t\t(rectangle (start {-W:g} {Hh:g}) (end {W:g} {-Hh:g}) (stroke (width 0.254) (type default)) (fill (type background)))
\t\t)
\t\t(symbol "DRV8906-Q1_1_1"
{''.join(pins)}\t\t)
\t)
'''


def ensure_lib_symbol():
    t = pg.read_text(LIBF)
    if '(symbol "DRV8906-Q1"' in t:
        return
    k = t.rstrip().rfind(')')
    t = t[:k] + sym_def() + t[k:]
    pg.write_text(LIBF, t)


# ------------------------------------------------------------------ schematic helpers (as motor_trim.py)
def lib(libid):
    lb, name = libid.split(':')
    path = LIBF if lb == 'rex' else SY + lb + '.kicad_sym'
    try:
        raw = lib_block(path, name)
    except KeyError:
        # older project-library entries ("rex:+VIN", 2-space format): reuse the copy already embedded in sheet 21
        src = pg.read_text(F21)
        i = src.find('(symbol "%s"' % libid)
        if i < 0:
            raise
        raw = src[i:block_span(src, i)]
    blk = embed(raw, libid)
    return blk, sym_pins_from_block(blk)


def add_libsym(t, libid, blk):
    if '(symbol "%s"' % libid in t:
        return t
    i = t.find('\t(lib_symbols\n') + len('\t(lib_symbols\n')
    return t[:i] + '\t\t' + blk.replace('\n', '\n\t') + '\n' + t[i:]


def sheet_path(t):
    return re.search(r'\(instances\s*\(project "rex"\s*\(path "([^"]+)"', t).group(1)


def max_pwr(t):
    return max([int(x) for x in re.findall(r'"#PWR0?(\d+)"', t)] + [0])


def place(libid, ref, value, fp, x, y, nets, path, pwr, lcsc=None, extra=None, keep_uuid=None):
    blk, pins = lib(libid)
    s = symbol_inst(libid, ref, value, fp, x, y, [p[0] for p in pins], path, lcsc=lcsc, extra=extra)
    if keep_uuid:
        i = s.find('(uuid "'); j = s.find('"', i + 7)
        s = s[:i + 7] + keep_uuid + s[j:]
    out = [s]
    need = {libid: blk}
    for num, px, py, ang in pins:
        X, Y = x + px, y - py
        net = nets[num]
        if net == 'NC':
            out.append(noconnect_txt(X, Y))
        elif net.startswith('P:'):
            plib = net[2:]; pblk, ppins = lib(plib); need[plib] = pblk
            out.append(symbol_inst(plib, '#PWR0%d' % pwr[0], plib.split(':')[1], '', X, Y, [ppins[0][0]], path, inbom=False))
            pwr[0] += 1
        elif net.startswith('G:'):
            out.append(label_txt('global_label', net[2:], X, Y, label_angle_for_pin(ang)))
        else:
            out.append(label_txt('label', net[2:], X, Y, label_angle_for_pin(ang)))
    return ''.join(out), need


def delete_spans(t, spans):
    for s, e in sorted(set(spans), reverse=True):
        while s > 0 and t[s - 1] == '\t':
            s -= 1
        if t[e:e + 1] == '\n':
            e += 1
        t = t[:s] + t[e:]
    return t


def top_insert_at(t):
    """Index for new top-level items: before the top-level (embedded_fonts) or the file's closing paren.
    (A plain rfind('\\t(embedded_fonts') can hit one nested in an embedded lib symbol.)"""
    i = t.rfind('\n\t(embedded_fonts')
    if i >= 0:
        return i + 1
    return t.rstrip().rfind(')')


def set_prop(t, ref, name, val):
    """Set a property of the symbol with this Reference (exact block edit)."""
    root, sp = parse_top(t)
    for n, s, e in sp:
        if n[0] == 'symbol' and prop(n, 'Reference') == ref:
            blk = t[s:e]
            new = re.sub(r'(\(property "%s" ")[^"]*(")' % re.escape(name), lambda m: m.group(1) + val + m.group(2), blk, count=1)
            if new == blk and '(property "%s"' % name not in blk:
                raise SystemExit(f'{ref}: no property {name}')
            return t[:s] + new + t[e:]
    raise SystemExit(f'no symbol {ref}')


# ------------------------------------------------------------------ sheet 21
t = pg.read_text(F21)
if 'DRV8906-Q1' in t:
    raise SystemExit('already applied')
ensure_lib_symbol()
root, sp = parse_top(t)
lp = libpins(root)
path21 = sheet_path(t)
REMOVE = ('U19', 'J11', 'C279', 'C280', 'C281', 'R252', 'C287')
pos, kept_uuid, pinpos = {}, {}, set()
for n, s, e in sp:
    if n[0] == 'symbol' and prop(n, 'Reference') in REMOVE:
        ref = prop(n, 'Reference')
        a = first(n, 'at'); pos[ref] = (float(a[1]), float(a[2]))
        kept_uuid[ref] = unq(first(n, 'uuid')[1])
        for num, p in sym_pins(n, lp, 0):
            pinpos.add(p)
        pos.setdefault('_spans', []).append((s, e))
assert set(REMOVE) <= set(pos), set(REMOVE) - set(pos)
dels = list(pos.pop('_spans'))
for n, s, e in sp:
    if n[0] in ('label', 'global_label', 'no_connect'):
        a = first(n, 'at')
        if (R(a[1]), R(a[2])) in pinpos:
            dels.append((s, e))
    if n[0] == 'symbol' and (prop(n, 'Reference') or '').startswith('#'):
        a = first(n, 'at')
        if (R(a[1]), R(a[2])) in pinpos:
            dels.append((s, e))
t = delete_spans(t, dels)
# R251: 0R link -> 10 mOhm 2512 shunt (same nets +VIN / MOT_VM)
t = set_prop(t, 'R251', 'Value', '10m 1W')
t = set_prop(t, 'R251', 'Footprint', 'Resistor_SMD:R_2512_6332Metric')
t = set_prop(t, 'R251', 'LCSC', 'C1518135')

allrefs = set()
for f in os.listdir(D):
    if f.endswith('.kicad_sch'):
        allrefs |= set(re.findall(r'\(reference "([A-Z]+\d+)"\)', pg.read_text(D + '/' + f)))
allrefs -= set(REMOVE) - {'U19', 'J11'}


def nxt(p):
    n = max(int(r[len(p):]) for r in allrefs if re.fullmatch(p + r'\d+', r)) + 1
    allrefs.add('%s%d' % (p, n)); return '%s%d' % (p, n)


pwr = [max(max_pwr(pg.read_text(D + '/' + f)) for f in os.listdir(D) if f.endswith('.kicad_sch')) + 1]
ux, uy = pos['U19']; jx, jy = pos['J11']
U19 = {'1': GND, '13': GND, '24': GND, '25': GND, '2': 'L:MOT_OUT1', '23': 'L:MOT_OUT2', '14': 'L:MOT_OUT3',
       '11': 'L:MOT_OUT4', '3': 'L:MOT_OUT5', '10': 'L:MOT_OUT6', '16': 'L:MOT_VM', '21': 'L:MOT_VM', '6': V33,
       '8': 'G:MOT_nSLEEP', '19': 'G:ECSPI1_SS0', '20': 'G:ECSPI1_SCLK', '5': 'G:ECSPI1_MOSI', '7': 'G:ECSPI1_MISO',
       '12': 'G:MOT_nFAULT', '4': 'NC', '9': 'NC', '15': 'NC', '17': 'NC', '18': 'NC', '22': 'NC'}
J11 = {'1': 'L:MOT_OUT1', '2': 'L:MOT_OUT5', '3': 'L:MOT_OUT6', '4': 'L:MOT_OUT4', '5': 'L:MOT_OUT3',
       '6': 'L:MOT_OUT2', 'MP': GND}
body, need = '', {}
for args in (
        ('rex:DRV8906-Q1', 'U19', 'DRV8906-Q1', 'Package_SO:HTSSOP-24-1EP_4.4x7.8mm_P0.65mm_EP3.4x7.8mm_Mask2.4x4.68mm_ThermalVias',
         ux, uy, U19, 'C1858362', {'Note': 'DRV8906QPWPRQ1; 6 half-bridges 1 A RMS, SPI; exposed pad to GND'}, kept_uuid['U19']),
        ('Connector_Generic_MountingPin:Conn_01x06_MountingPin', 'J11', 'Pico-Lock 504050-0691',
         'Connector_Molex:Molex_Pico-Lock_504050-0691_1x06-1MP_P1.50mm_Horizontal', jx, jy, J11, 'C563981',
         {'Note': 'Motor outputs in U19 perimeter order: OUT1 OUT5 OUT6 OUT4 OUT3 OUT2'}, kept_uuid['J11'])):
    s_, n_ = place(*args[:6], args[6], path21, pwr, lcsc=args[7], extra=args[8], keep_uuid=args[9])
    body += s_; need.update(n_)
ina = nxt('U')
for libid, ref, val, fp, x, y, nets, lcsc, note in (
        ('Sensor_Energy:INA226', ina, 'INA226AIDGSR', 'Package_SO:MSOP-10_3x3mm_P0.5mm', ux + 50.8, uy,
         {'1': GND, '2': V33, '3': 'G:MOT_ALERT', '4': 'G:I2C3_SDA', '5': 'G:I2C3_SCL', '6': V33, '7': GND,
          '8': 'L:MOT_VM', '9': 'L:MOT_VM', '10': VIN}, 'C49851', 'motor supply current/voltage monitor, I2C3 0x41, shunt R251 10 mOhm'),
        ('Device:C', nxt('C'), '100n', FP_C4, ux + 71.12, uy, {'1': V33, '2': GND}, 'C1525', 'INA226 VS decoupling'),
        ('Device:R', nxt('R'), '10k', FP_R, ux + 71.12, uy + 15.24, {'1': 'G:MOT_ALERT', '2': V33}, 'C25744', 'ALERT pull-up')):
    s_, n_ = place(libid, ref, val, fp, x, y, nets, path21, pwr, lcsc=lcsc, extra={'Note': note})
    body += s_; need.update(n_)
body += text_txt('Motor: DRV8906-Q1 6 half-bridges (SPI on ECSPI1, internal PWM), 12 V from +VIN through the 10 mOhm '
                 'INA226 shunt R251.\\nJ11 Pico-Lock pinout = U19 perimeter order for planar wiring. Current sense: '
                 '%s on I2C3 at 0x41, ALERT to i.MX6 R24.' % ina, ux - 30.48, uy - 30.48)
for libid, blk in need.items():
    t = add_libsym(t, libid, blk)
k = top_insert_at(t)
t = t[:k] + body + t[k:]
pg.write_text(F21, t)
print('sheet 21: U19 -> DRV8906-Q1, J11 -> Pico-Lock 6, removed C279 C280 C281 R252 C287, R251 -> 10m shunt, added',
      ina, 'C/R')

# ------------------------------------------------------------------ all sheets: label renames / PWM pads -> NC
for f in sorted(os.listdir(D)):
    if not f.endswith('.kicad_sch'):
        continue
    p = D + '/' + f
    t = pg.read_text(p)
    t0 = t
    t = t.replace('(global_label "MOT_DRVOFF"', '(global_label "MOT_nFAULT"')
    t = t.replace('(global_label "MOT_BRAKE"', '(global_label "MOT_ALERT"')
    root, sp = parse_top(t)
    dels, ncs = [], []
    for n, s, e in sp:
        if n[0] == 'global_label' and unq(n[1]) in ('MOT_PWM1', 'MOT_PWM2', 'MOT_PWM3', 'MOT_PWM4'):
            if f.startswith('[21]'):
                continue                    # sheet 21 copies were deleted with U19
            a = first(n, 'at')
            dels.append((s, e)); ncs.append((float(a[1]), float(a[2])))
    if dels:
        t = delete_spans(t, dels)
        k = top_insert_at(t)
        t = t[:k] + ''.join(noconnect_txt(x, y) for x, y in ncs) + t[k:]
    if t != t0:
        pg.write_text(p, t)
        print(f, 'labels updated', len(ncs), 'PWM pads -> NC')

# ------------------------------------------------------------------ net classes (additive edit of rex.kicad_pro)
pp = D + '/rex.kicad_pro'
s = pg.read_text(pp)
d = json.loads(s)
assert json.dumps(d, indent=2) + '\n' == s, 'rex.kicad_pro does not round-trip; refusing to edit'
ns = d['net_settings']
base = next(c for c in ns['classes'] if c['name'] == 'Default')
# 0.4 mm / 0.15 mm leaves the 0.65 mm-pitch HTSSOP pins without neck-down; widen.py grows the runs afterwards
for name, w, pats in (('MOTOR_OUT', 0.4, ['*/MOT_OUT*', 'MOT_OUT*']), ('MOTOR_VM', 0.4, ['*/MOT_VM', 'MOT_VM'])):
    if any(c['name'] == name for c in ns['classes']):
        continue
    c = dict(base); c.update(name=name, track_width=w, clearance=0.15, via_diameter=0.8, via_drill=0.4,
                             priority=max(x.get('priority', 0) for x in ns['classes'] if x['name'] != 'Default') + 1)
    ns['classes'].append(c)
    for pat in pats:
        ns['netclass_patterns'].append({'netclass': name, 'pattern': pat})
pg.write_text(pp, json.dumps(d, indent=2) + '\n')
print('net classes MOTOR_OUT and MOTOR_VM (0.4 mm / 0.15 mm) added')
