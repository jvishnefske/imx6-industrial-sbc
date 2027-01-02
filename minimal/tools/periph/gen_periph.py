"""Ethernet switch (KSZ9893RNX) on sheet [13], new sheet [21] PERIPHERALS (Qwiic, RS485, DRV8718S),
J6/MagJack removal from [20], U1 ball labels, I2C1 pull-up DNP. Works on a copy in W.

usage: gen_periph.py WORK_DIR   (WORK_DIR holds base.net.xml, the netlist of the starting schematic, and patch_io.py
                                 with the [20] IO sheet patch; the edited copy
                                 of this checkout's minimal/ is written to WORK_DIR/wip; the 2026-11-20 run used a
                                 scratch dir whose inputs were not kept)"""
import sys, os, re, glob, shutil, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # helpers
from sch import R, libpins, prop, sym_pins
from schlib import (SY, block_span, embed, find, first, fnum, label_angle_for_pin, label_txt, lib_block,
                    noconnect_txt, parse_top, sym_pins_from_block, symbol_inst, text_txt, unq, xform_angle)
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

if len(sys.argv) != 2:
    sys.exit(__doc__)
P = pg.path(sys.argv[1])
M = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # this checkout's minimal/
W = P + '/wip'
if os.path.exists(W): shutil.rmtree(W)
os.makedirs(W)
for f in glob.glob(M + '/*.kicad_sch') + [M + '/imx6rex.kicad_sym', M + '/rex.kicad_pro', M + '/sym-lib-table', M + '/fp-lib-table', M + '/rex.kicad_dru']:
    shutil.copy(f, W)
shutil.copytree(M + '/rex.pretty', W + '/rex.pretty')

ROOT_UUID = '374df68c-14cd-4a6f-8fd1-e97fb7118726'
F13 = '[13] - ETHERNET PHY-SchDoc.kicad_sch'
S13_FILE_UUID = '5ebb518c-03a9-4fd2-809e-ff8c6b188c0d'
PATH13 = '/%s/3fa318df-d681-43b1-a67c-b41a78e79c51' % ROOT_UUID
F21 = '[21] - PERIPHERALS.kicad_sch'
S21_UUID = 'b0a1c0de-0021-4a6e-9d10-000000000021'
PATH21 = '/%s/%s' % (ROOT_UUID, S21_UUID)
F20 = '[20] - IO.kicad_sch'

NET = ET.parse(pg.path(P + '/base.net.xml'))
PINS = collections.defaultdict(dict)
for n in NET.iter('net'):
    for d in n.iter('node'): PINS[d.get('ref')][d.get('pin')] = n.get('name')

# ------------------------------------------------------------------ libraries
def file_lib(path, libid):
    t = pg.read_text(path)
    i = t.find('(symbol "%s"' % libid)
    while i >= 0 and t[i - 1] not in '\t\n ':
        i = t.find('(symbol "%s"' % libid, i + 1)
    if i < 0: raise KeyError(libid)
    return t[i:block_span(t, i)]

def any_lib(libid):
    for f in sorted(glob.glob(W + '/*.kicad_sch')):
        try: return file_lib(f, libid)
        except KeyError: pass
    raise KeyError(libid)

def pin_txt(num, name, x, y, ang, etype='passive'):
    return ('\t\t\t(pin %s line\n\t\t\t\t(at %s %s %d)\n\t\t\t\t(length 2.54)\n\t\t\t\t(name "%s"\n\t\t\t\t\t(effects\n\t\t\t\t\t\t(font\n\t\t\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t)\n'
            '\t\t\t\t(number "%s"\n\t\t\t\t\t(effects\n\t\t\t\t\t\t(font\n\t\t\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t)\n\t\t\t)\n') % (etype, fnum(x), fnum(y), ang, name, num)

def prop_lib(name, val, y, hide=False):
    h = '\n\t\t\t\t(hide yes)' if hide else ''
    return '\t\t(property "%s" "%s"\n\t\t\t(at 0 %s 0)\n\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)%s\n\t\t\t)\n\t\t)\n' % (name, val, fnum(y), h)

def mksym(name, ref, value, fp, desc, left, right, w=25.4):
    n = max(len(left), len(right))
    h = (n + 1) * 2.54
    top = round((n - 1) / 2) * 2.54
    s = '(symbol "%s"\n\t\t(pin_names\n\t\t\t(offset 1.016)\n\t\t)\n\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n' % name
    s += prop_lib('Reference', ref, top + 2.54 * 2) + prop_lib('Value', value, -(h - top) - 2.54) + prop_lib('Footprint', fp, 0, True)
    s += prop_lib('Datasheet', '', 0, True) + prop_lib('Description', desc, 0, True)
    s += '\t\t(symbol "%s_0_1"\n\t\t\t(rectangle\n\t\t\t\t(start %s %s)\n\t\t\t\t(end %s %s)\n\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n' % (
        name.split(':')[-1], fnum(-w / 2), fnum(top + 2.54), fnum(w / 2), fnum(top - n * 2.54))
    s += '\t\t(symbol "%s_1_1"\n' % name.split(':')[-1]
    for i, p in enumerate(left):
        if p: s += pin_txt(p[0], p[1], -w / 2 - 2.54, top - i * 2.54, 0, p[2] if len(p) > 2 else 'passive')
    for i, p in enumerate(right):
        if p: s += pin_txt(p[0], p[1], w / 2 + 2.54, top - i * 2.54, 180, p[2] if len(p) > 2 else 'passive')
    s += '\t\t)\n\t\t(embedded_fonts no)\n\t)'
    return s

HX_L = [(str(1 + 3 * k), 'TCT%d' % (k + 1)) if j == 0 else (str(1 + 3 * k + j), 'TD%d%s' % (k + 1, '+' if j == 1 else '-')) for k in range(4) for j in range(3)]
HX_R = []
for k in range(4):
    HX_R += [(str(24 - 3 * k), 'MCT%d' % (k + 1)), (str(23 - 3 * k), 'MX%d+' % (k + 1)), (str(22 - 3 * k), 'MX%d-' % (k + 1))]
HX_BLK = mksym('imx6rex:HX5008NL', 'T', 'HX5008NLT', 'rex:Pulse_HX5008NL', 'Gigabit LAN transformer, 4ch 1CT:1CT, separate centre taps', HX_L, HX_R, 20.32)

DRV_L = [('1', 'SCLK', 'input'), ('2', 'SDI', 'input'), ('3', 'SDO', 'output'), ('56', '~{SCS}', 'input'), None,
         ('4', 'IN1', 'input'), ('5', 'IN2', 'input'), ('6', 'IN3', 'input'), ('7', 'IN4', 'input'), ('8', '~{SLEEP}', 'input'),
         ('9', 'DRVOFF/~{FLT}', 'bidirectional'), ('14', 'BRAKE', 'input'), None,
         ('10', 'AREF', 'power_in'), ('12', 'SO1', 'output'), ('13', 'SO2', 'output'), ('15', 'SP1', 'input'), ('16', 'SN1', 'input'),
         ('17', 'SP2', 'input'), ('18', 'SN2', 'input'), None,
         ('55', 'DVDD', 'power_in'), ('38', 'PVDD', 'power_in'), ('39', 'DRAIN', 'input'), ('37', 'VCP', 'passive'), ('36', 'CP1H', 'passive'),
         ('35', 'CP1L', 'passive'), ('34', 'CP2H', 'passive'), ('33', 'CP2L', 'passive'), ('40', 'NC', 'no_connect'), None,
         ('11', 'AGND', 'power_in'), ('32', 'GND', 'power_in'), ('54', 'DGND', 'power_in'), ('25', 'PGND1', 'power_in'), ('47', 'PGND2', 'power_in'), ('57', 'EP', 'power_in')]
HB = {1: (21, 20, 19), 2: (22, 23, 24), 3: (28, 27, 26), 4: (29, 30, 31), 5: (43, 42, 41), 6: (44, 45, 46), 7: (50, 49, 48), 8: (51, 52, 53)}
DRV_R = []
for k in range(1, 9):
    gh, sh, gl = HB[k]
    DRV_R += [(str(gh), 'GH%d' % k, 'output'), (str(sh), 'SH%d' % k, 'input'), (str(gl), 'GL%d' % k, 'output')]
    if k in (2, 4, 6): DRV_R.append(None)
DRV_BLK = mksym('imx6rex:DRV8718S', 'U', 'DRV8718SQRVJRQ1', 'Package_DFN_QFN:QFN-56-1EP_8x8mm_P0.5mm_EP5.6x5.6mm_ThermalVias',
                'TI DRV8718S-Q1 8-ch half-bridge smart gate driver, SPI, VQFN-56 (RVJ)', DRV_L, DRV_R, 30.48)
pins_all = {p[0] for p in DRV_L + DRV_R if p}
assert pins_all == {str(i) for i in range(1, 58)}, sorted(pins_all, key=int)

LIBS = {}
def lib(libid):
    if libid in LIBS: return LIBS[libid]
    if libid == 'imx6rex:HX5008NL': blk = HX_BLK
    elif libid == 'imx6rex:DRV8718S': blk = DRV_BLK
    elif libid.split(':')[0] in ('power', 'rex', 'imx6rex') or libid.startswith('ram2:'):
        try:
            blk = any_lib(libid)
        except KeyError:
            v = any_lib(libid + '_1'); bare = libid.split(':')[1]
            blk = v.replace('(symbol "%s_1"' % libid, '(symbol "%s"' % libid, 1).replace('(symbol "%s_1_' % bare, '(symbol "%s_' % bare)
        LIBS[libid] = (blk, sym_pins_from_block(blk)); return LIBS[libid]
    else:
        lb, name = libid.split(':')
        blk = embed(lib_block(SY + lb + '.kicad_sym', name), libid)
    LIBS[libid] = (blk, sym_pins_from_block(blk))
    return LIBS[libid]

# ------------------------------------------------------------------ old sheet-13 parts kept
old13 = pg.read_text(W + '/' + F13)
oroot, osp = parse_top(old13)
OLD = {}
for n, s, e in osp:
    if n[0] == 'symbol':
        ref = prop(n, 'Reference')
        if ref.startswith('#'): continue
        OLD[ref] = dict(libid=unq(first(n, 'lib_id')[1]), value=prop(n, 'Value'), fp=prop(n, 'Footprint'), lcsc=prop(n, 'LCSC'),
                        dnp=(first(n, 'dnp') or ['', 'no'])[1] == 'yes')
        if OLD[ref]['libid'] not in LIBS:
            blk = file_lib(W + '/' + F13, OLD[ref]['libid'])
            LIBS[OLD[ref]['libid']] = (blk, sym_pins_from_block(blk))

PWR = {'GND': 'P:power:GND', '+3V3': 'P:power:+3V3', '+2V5': 'P:power:+2V5', '+1V375': 'P:imx6rex:+1V375', '+1V2_ETH': 'P:rex:+1V2_ETH',
       '+2V5_ETH_DVDDH': 'P:imx6rex:+2V5_ETH_DVDDH', '+1V2_ETH_DVDDL': 'P:imx6rex:+1V2_ETH_DVDDL', '+3V3_ETH_AVDDH': 'P:imx6rex:+3V3_ETH_AVDDH',
       '+1V2_ETH_AVDDL': 'P:rex:+1V2_ETH_AVDDL', '+VIN': 'P:rex:+VIN'}
GLOB = {'POK_3V3', 'RGMII_INT', 'RGMII_RSTn', 'RGMII_RXCLK', 'RGMII_RXD0', 'RGMII_RXD1', 'RGMII_RXD2', 'RGMII_RXD3', 'RGMII_RXDV',
        'RGMII_TXCLK', 'RGMII_TXD0', 'RGMII_TXD1', 'RGMII_TXD2', 'RGMII_TXD3', 'RGMII_TXEN', 'I2C1_SCL', 'I2C1_SDA'}
def netspec(name):
    base = name.split('/')[-1]
    if base in PWR: return PWR[base]
    if base in GLOB: return 'G:' + base
    return 'L:' + base

class Sheet:
    def __init__(self): self.parts = []
    def add(self, ref, libid, value, fp, lcsc, nets, **o): self.parts.append((ref, libid, value, fp, lcsc, nets, o))

FP_R = 'Resistor_SMD:R_0402_1005Metric'; FP_C4 = 'Capacitor_SMD:C_0402_1005Metric'; FP_C6 = 'Capacitor_SMD:C_0603_1608Metric'
FP_C12 = 'Capacitor_SMD:C_1206_3216Metric'; FP_R6 = 'Resistor_SMD:R_0603_1608Metric'
CNT = {'R': 227, 'C': 267}
def nxt(p):
    r = '%s%d' % (p, CNT[p]); CNT[p] += 1; return r

# ================================================================== sheet 13: KSZ9893RNX
s13 = Sheet()
KEEP = ['U9', 'FB3', 'FB4', 'FB6', 'FB7', 'FB8', 'TP5', 'R75', 'R83', 'R89', 'R95', 'R96', 'R98'] + \
       ['C%d' % i for i in list(range(177, 191)) + list(range(194, 203)) + [248, 249]]
G = 'Power: U9 1.2 V buck + rail filters (kept from KSZ9021 design; KSZ9893 1.2V budget AVDDL 190 mA + DVDDL 250 mA = 440 mA < 600 mA)'
for ref in KEEP:
    o = OLD[ref]
    nets = {p: netspec(n) for p, n in PINS[ref].items()}
    s13.add(ref, o['libid'], o['value'], o['fp'], o['lcsc'], nets, group=G if ref.startswith(('U9', 'FB', 'TP', 'C17', 'C18', 'C19', 'C20', 'C24')) else 'RGMII straps / reset / interrupt', dnp=o['dnp'])
# regroup: move straps after
s13.parts.sort(key=lambda p: 0 if p[6]['group'] == G else 1)
GS = 'RGMII straps / reset / interrupt'

V25 = 'P:imx6rex:+2V5_ETH_DVDDH'; GND = 'P:power:GND'
U = {}
U.update({'5': 'P:rex:+1V2_ETH_AVDDL', '11': 'P:rex:+1V2_ETH_AVDDL', '16': 'P:rex:+1V2_ETH_AVDDL', '56': 'P:rex:+1V2_ETH_AVDDL', '64': 'P:rex:+1V2_ETH_AVDDL'})
U.update({k: 'P:imx6rex:+1V2_ETH_DVDDL' for k in ('20', '34', '37', '41', '51', '55')})
U.update({k: 'P:imx6rex:+3V3_ETH_AVDDH' for k in ('8', '19', '61')})
U.update({k: V25 for k in ('26', '38', '54')})
U.update({'59': GND, '65': GND, '39': 'NC', '40': 'NC'})
U.update({'21': 'G:RGMII_RXD3', '22': 'G:RGMII_RXD2', '23': 'G:RGMII_RXD1', '24': 'G:RGMII_RXD0', '25': 'L:RGMII_R_RXCLK', '27': 'G:RGMII_RXDV',
          '28': 'L:SW_RX_ER', '29': 'G:RGMII_TXD3', '30': 'G:RGMII_TXD2', '31': 'G:RGMII_TXD1', '32': 'G:RGMII_TXD0', '33': 'G:RGMII_TXCLK',
          '35': 'G:RGMII_TXEN', '36': 'NC'})
U.update({'42': 'L:SW_LED2_0', '43': 'L:SW_LED2_1', '52': 'L:SW_LED1_0', '53': 'L:SW_LED1_1', '44': 'L:SW_PME_N', '45': 'G:RGMII_INT',
          '46': 'G:RGMII_RSTn', '47': 'NC', '48': 'G:I2C1_SDA', '49': 'NC', '50': 'G:I2C1_SCL', '57': 'L:SW_XO', '58': 'L:SW_XI', '60': 'L:SW_ISET'})
for port, pins in ((1, ('62', '63', '1', '2', '3', '4', '6', '7')), (2, ('9', '10', '12', '13', '14', '15', '17', '18'))):
    for i, pr in enumerate('ABCD'):
        U[pins[2 * i]] = 'L:P%d_TRX%s_P' % (port, pr); U[pins[2 * i + 1]] = 'L:P%d_TRX%s_N' % (port, pr)
GK = 'U8 KSZ9893RNXI 3-port GbE switch (2x PHY + RGMII port 3 to i.MX6), I2C management'
s13.add('U8', 'Interface_Ethernet:KSZ9893RNX', 'KSZ9893RNXI', 'Package_DFN_QFN:QFN-64-1EP_8x8mm_P0.4mm_EP6.5x6.5mm', 'C633484', U, group=GK)
s13.add('Y3', 'Device:Crystal_GND24', '25MHz 12pF', 'Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm', 'C9006', {'1': 'L:SW_XI', '3': 'L:SW_XO', '2': GND, '4': GND}, group=GK)
s13.add('C175', 'Device:C', '15p', FP_C4, 'C1548', {'1': 'L:SW_XI', '2': GND}, group=GK)
s13.add('C176', 'Device:C', '15p', FP_C4, 'C1548', {'1': 'L:SW_XO', '2': GND}, group=GK)
s13.add('R84', 'Device:R', '6.04k 1%', FP_R, 'C25913', {'1': 'L:SW_ISET', '2': GND}, group=GK)
# straps (DS00002420E Table 3-3): RXD3,RXD2=11 RGMII (R95,R96 kept); RXD1,RXD0=01 I2C (R98 kept pull-up, new pull-down on RXD1);
# RX_ER,PME_N=01 AN+EEE; RX_CTL=0 normal; LEDx_y default 1 via internal pull-up + LED to VDDIO
s13.add(nxt('R'), 'Device:R', '10k', FP_R, 'C25744', {'1': 'G:RGMII_RXD1', '2': GND}, group=GS, note='strap RXD1=0 (I2C mgmt)')
s13.add(nxt('R'), 'Device:R', '10k', FP_R, 'C25744', {'1': 'G:RGMII_RXDV', '2': GND}, group=GS, note='strap RX_CTL=0 normal mode')
s13.add(nxt('R'), 'Device:R', '10k', FP_R, 'C25744', {'1': 'L:SW_RX_ER', '2': GND}, group=GS, note='strap RX_ER=0')
s13.add(nxt('R'), 'Device:R', '10k', FP_R, 'C25744', {'1': 'L:SW_PME_N', '2': V25}, group=GS, note='strap PME_N=1 (AN+EEE); external pull required')
s13.add(nxt('R'), 'Device:R', '2.2k', FP_R, 'C25879', {'1': 'G:I2C1_SCL', '2': V25}, group=GS, note='I2C1 pull-up to switch VDDIO 2.5V (R46/R47 3V3 pull-ups set DNP)')
s13.add(nxt('R'), 'Device:R', '2.2k', FP_R, 'C25879', {'1': 'G:I2C1_SDA', '2': V25}, group=GS)
s13.add(nxt('C'), 'Device:C', '1u', FP_C4, 'C29266', {'1': 'G:RGMII_RSTn', '2': GND}, group=GS, note='RESET_N RC with R75 (DS fig 7-2)')
# ports
for port, jref, tref in ((1, 'J6', 'T1'), (2, 'J8', 'T2')):
    Gp = 'Port %d: %s HX5008NLT discrete magnetics (separate centre taps, DS 7.2) + %s RJ45' % (port, tref, jref)
    tn = {}
    for k, pr in enumerate('ABCD'):
        tn[str(3 * k + 1)] = 'L:P%d_TCT%s' % (port, pr)
        tn[str(3 * k + 2)] = 'L:P%d_TRX%s_P' % (port, pr); tn[str(3 * k + 3)] = 'L:P%d_TRX%s_N' % (port, pr)
        tn[str(24 - 3 * k)] = 'L:P%d_MCT%s' % (port, pr)
        tn[str(23 - 3 * k)] = 'L:P%d_MX%s_P' % (port, pr); tn[str(22 - 3 * k)] = 'L:P%d_MX%s_N' % (port, pr)
    s13.add(tref, 'imx6rex:HX5008NL', 'HX5008NLT', 'rex:Pulse_HX5008NL', 'C962544', tn, group=Gp)
    for pr in 'ABCD':
        s13.add(nxt('C'), 'Device:C', '100n', FP_C4, 'C1525', {'1': 'L:P%d_TCT%s' % (port, pr), '2': GND}, group=Gp, note='separate CT cap (DS 7.2)')
    for pr in 'ABCD':
        s13.add(nxt('R'), 'Device:R', '75R', FP_R, 'C25133', {'1': 'L:P%d_MCT%s' % (port, pr), '2': 'L:P%d_BS' % port}, group=Gp)
    s13.add(nxt('C'), 'Device:C', '1n 2kV', FP_C12, 'C9196', {'1': 'L:P%d_BS' % port, '2': 'L:ETH_CHASSIS'}, group=Gp, note='Bob-Smith to chassis')
    jn = {'1': 'L:P%d_MXA_P' % port, '2': 'L:P%d_MXA_N' % port, '3': 'L:P%d_MXB_P' % port, '6': 'L:P%d_MXB_N' % port,
          '4': 'L:P%d_MXC_P' % port, '5': 'L:P%d_MXC_N' % port, '7': 'L:P%d_MXD_P' % port, '8': 'L:P%d_MXD_N' % port,
          '9': 'L:P%d_LEDG_A' % port, '10': 'L:SW_LED%d_0' % port, '11': 'L:P%d_LEDY_A' % port, '12': 'L:SW_LED%d_1' % port, 'SH': 'L:ETH_CHASSIS'}
    s13.add(jref, 'Connector:8P8C_LED_Shielded', 'RJ45-B-1x1', 'rex:RJ45_BOOMELE_RJ45-B-1x1', 'C138392', jn, group=Gp)
    s13.add(nxt('R'), 'Device:R', '220R', FP_R, 'C25091', {'1': 'L:P%d_LEDG_A' % port, '2': V25}, group=Gp, note='LED (link/act); pin 9 assumed anode - verify')
    s13.add(nxt('R'), 'Device:R', '220R', FP_R, 'C25091', {'1': 'L:P%d_LEDY_A' % port, '2': V25}, group=Gp)
s13.add('FB9', 'Device:FerriteBead', 'GZ2012D101TF', 'Inductor_SMD:L_0805_2012Metric', 'C1015', {'1': 'L:ETH_CHASSIS', '2': GND}, group='Chassis')

# ================================================================== sheet 21: peripherals
s21 = Sheet()
V33 = 'P:power:+3V3'; VIN = 'P:rex:+VIN'
G = 'J9 Qwiic (SparkFun) I2C - i.MX6 I2C3 (GPIO_5/GPIO_6, NVCC_GPIO 3.3 V)'
s21.add('J9', 'Connector_Generic_MountingPin:Conn_01x04_MountingPin', 'Qwiic SM04B-SRSS-TB', 'Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal', 'C160404',
        {'1': GND, '2': V33, '3': 'G:I2C3_SDA', '4': 'G:I2C3_SCL', 'MP': GND}, group=G)
s21.add(nxt('R'), 'Device:R', '4.7k', FP_R, 'C25900', {'1': 'G:I2C3_SCL', '2': V33}, group=G, note='fit; DNP if Qwiic devices provide pull-ups')
s21.add(nxt('R'), 'Device:R', '4.7k', FP_R, 'C25900', {'1': 'G:I2C3_SDA', '2': V33}, group=G)
G = 'U20 RS485 half duplex (SP3485) - i.MX6 UART3 (SD4_CMD TX, SD4_CLK RX, SD3_RESET RTS->DE/RE)'
s21.add('U20', 'Interface_UART:LTC2850xS8', 'SP3485EN-L/TR', 'Package_SO:SOIC-8_3.9x4.9mm_P1.27mm', 'C8963',
        {'1': 'G:UART3_RXD', '2': 'G:RS485_DE', '3': 'G:RS485_DE', '4': 'G:UART3_TXD', '5': GND, '6': 'L:RS485_A', '7': 'L:RS485_B', '8': V33}, group=G)
s21.add(nxt('C'), 'Device:C', '100n', FP_C4, 'C1525', {'1': V33, '2': GND}, group=G)
s21.add(nxt('R'), 'Device:R', '10k', FP_R, 'C25744', {'1': 'G:RS485_DE', '2': GND}, group=G, note='receive at reset')
s21.add(nxt('R'), 'Device:R', '680R', FP_R, 'C25130', {'1': 'L:RS485_A', '2': V33}, group=G, note='failsafe bias')
s21.add(nxt('R'), 'Device:R', '680R', FP_R, 'C25130', {'1': 'L:RS485_B', '2': GND}, group=G)
s21.add(nxt('R'), 'Device:R', '120R', FP_R, 'C25079', {'1': 'L:RS485_A', '2': 'L:RS485_B'}, group=G, dnp=True, note='termination, fit at bus end')
s21.add('D5', 'Diode:SM712_SOT23', 'SM712', 'Package_TO_SOT_SMD:SOT-23', 'C521963', {'1': 'L:RS485_A', '2': 'L:RS485_B', '3': GND}, group=G)
s21.add('J10', 'Connector_Generic:Conn_01x03', 'KF350-3.5-3P', 'TerminalBlock_Phoenix:TerminalBlock_Phoenix_PT-1,5-3-3.5-H_1x03_P3.50mm_Horizontal', 'C474893',
        {'1': 'L:RS485_A', '2': 'L:RS485_B', '3': GND}, group=G)
G = 'U19 DRV8718S-Q1 8 half-bridge gate driver (C3019561) - ECSPI1, PWM1-4; power stage on breakout J11'
D = {'1': 'G:ECSPI1_SCLK', '2': 'G:ECSPI1_MOSI', '3': 'G:ECSPI1_MISO', '56': 'G:ECSPI1_SS0', '4': 'G:MOT_PWM1', '5': 'G:MOT_PWM2',
     '6': 'G:MOT_PWM3', '7': 'G:MOT_PWM4', '8': 'G:MOT_nSLEEP', '9': 'G:MOT_DRVOFF', '14': 'G:MOT_BRAKE', '10': V33, '55': V33,
     '12': 'L:MOT_SO1', '13': 'L:MOT_SO2', '15': 'L:MOT_SP1', '16': 'L:MOT_SN1', '17': 'L:MOT_SP2', '18': 'L:MOT_SN2',
     '38': 'L:MOT_VM', '39': 'L:MOT_DRAIN', '37': 'L:MOT_VCP', '36': 'L:MOT_CP1H', '35': 'L:MOT_CP1L', '34': 'L:MOT_CP2H', '33': 'L:MOT_CP2L',
     '40': 'NC', '11': GND, '32': GND, '54': GND, '25': GND, '47': GND, '57': GND}
for k, (gh, sh, gl) in HB.items():
    D[str(gh)] = 'L:MOT_GH%d' % k; D[str(sh)] = 'L:MOT_SH%d' % k; D[str(gl)] = 'L:MOT_GL%d' % k
s21.add('U19', 'imx6rex:DRV8718S', 'DRV8718SQRVJRQ1', 'Package_DFN_QFN:QFN-56-1EP_8x8mm_P0.5mm_EP5.6x5.6mm_ThermalVias', 'C3019561', D, group=G)
s21.add(nxt('C'), 'Device:C', '100n 50V', FP_C4, 'C307331', {'1': 'L:MOT_CP1H', '2': 'L:MOT_CP1L'}, group=G, note='charge pump flying cap')
s21.add(nxt('C'), 'Device:C', '100n 50V', FP_C4, 'C307331', {'1': 'L:MOT_CP2H', '2': 'L:MOT_CP2L'}, group=G)
s21.add(nxt('C'), 'Device:C', '1u 50V', FP_C6, 'C15849', {'1': 'L:MOT_VCP', '2': 'L:MOT_VM'}, group=G, note='VCP to PVDD')
s21.add(nxt('C'), 'Device:C', '100n 50V', FP_C4, 'C307331', {'1': 'L:MOT_VM', '2': GND}, group=G)
s21.add(nxt('C'), 'Device:C', '10u 50V', FP_C12, 'C13585', {'1': 'L:MOT_VM', '2': GND}, group=G)
s21.add(nxt('C'), 'Device:C', '10u 50V', FP_C12, 'C13585', {'1': 'L:MOT_VM', '2': GND}, group=G)
s21.add(nxt('C'), 'Device:C_Polarized', '100u 50V', 'Capacitor_SMD:CP_Elec_6.3x7.7', 'C46550415', {'1': 'L:MOT_VM', '2': GND}, group=G)
s21.add(nxt('C'), 'Device:C', '1u', FP_C4, 'C29266', {'1': V33, '2': GND}, group=G, note='DVDD')
s21.add(nxt('C'), 'Device:C', '100n', FP_C4, 'C1525', {'1': V33, '2': GND}, group=G, note='AREF')
s21.add(nxt('R'), 'Device:R', '0R', FP_R6, 'C21189', {'1': VIN, '2': 'L:MOT_VM'}, group=G, note='VM from +VIN; remove to feed VM from J11')
s21.add(nxt('R'), 'Device:R', '0R', FP_R6, 'C21189', {'1': 'L:MOT_VM', '2': 'L:MOT_DRAIN'}, group=G, note='DRAIN sense = VM; remove if bridge supply differs')
s21.add(nxt('R'), 'Device:R', '10k', FP_R, 'C25744', {'1': 'G:MOT_nSLEEP', '2': GND}, group=G, note='sleep at reset')
s21.add(nxt('R'), 'Device:R', '10k', FP_R, 'C25744', {'1': 'G:MOT_DRVOFF', '2': V33}, group=G, note='drivers off at reset / nFLT pull-up')
BO = {'1': 'L:MOT_VM', '2': 'L:MOT_VM', '3': 'L:MOT_DRAIN', '4': GND}
seq = []
for k in range(1, 9): seq += ['L:MOT_GH%d' % k, 'L:MOT_SH%d' % k, 'L:MOT_GL%d' % k]
pos = 5
for i, nn in enumerate(seq):
    BO[str(pos)] = nn; pos += 1
    if i in (5, 11, 17): BO[str(pos)] = GND; pos += 1
BO.update({str(pos): 'L:MOT_SP1', str(pos + 1): 'L:MOT_SN1', str(pos + 2): 'L:MOT_SP2', str(pos + 3): 'L:MOT_SN2',
           str(pos + 4): 'L:MOT_SO1', str(pos + 5): 'L:MOT_SO2'})
pos += 6
while pos <= 40:
    BO[str(pos)] = V33 if pos == 39 else GND; pos += 1
assert len(BO) == 40, len(BO)
s21.add('J11', 'Connector_Generic:Conn_02x20_Odd_Even', 'Motor breakout 2x20 1.27', 'Connector_PinHeader_1.27mm:PinHeader_2x20_P1.27mm_Vertical', 'C71827', BO, group=G)

# ------------------------------------------------------------------ layout / write (same scheme as gen_io)
def build(sheet, path, file_uuid, title, comment, fname, pwr_start, paper='A1'):
    def bbox(pins):
        xs = [p[1] for p in pins]; ys = [p[2] for p in pins]
        return min(xs), max(xs), min(ys), max(ys)
    syms, lbls, texts = [], [], []
    pwr = [pwr_start]
    X0, Y0 = 30.48, 40.64
    x, y, rowh = X0, Y0, 0
    cur = None; MAXX = 760
    used = set()
    for ref, libid, value, fp, lcsc, nets, o in sheet.parts:
        blk, pins = lib(libid); used.add(libid)
        if o.get('group') != cur:
            first_group = cur is None
            cur = o.get('group')
            x = X0; y = Y0 if first_group else y + rowh + 20.32; rowh = 0
            texts.append(text_txt(cur, x, y - 7.62, 2.54))
        x0, x1, y0, y1 = bbox(pins)
        lw = 25.4
        wleft = -x0 + lw; wright = x1 + lw
        if x + wleft + wright > MAXX:
            x = X0; y += rowh + 12.7; rowh = 0
        sx = round((x + wleft) / 2.54) * 2.54
        sy = round((y + y1 + 5.08) / 2.54) * 2.54
        pinnums = [p[0] for p in pins]
        miss = set(pinnums) - set(nets)
        assert not miss, (ref, miss)
        extra = {'Note': o['note']} if o.get('note') else {}
        syms.append(symbol_inst(libid, ref, value, fp, sx, sy, pinnums, path, lcsc=lcsc, dnp=o.get('dnp', False), extra=extra))
        done = set()
        for num, px, py, ang in pins:
            X, Y = sx + px, sy - py
            key = (round(X * 100), round(Y * 100))
            if key in done: continue
            done.add(key)
            net = nets[num]; la = label_angle_for_pin(ang)
            if net == 'NC': lbls.append(noconnect_txt(X, Y))
            elif net.startswith('P:'):
                plib = net[2:]; pblk, ppins = lib(plib); used.add(plib)
                syms.append(symbol_inst(plib, '#PWR0%d' % pwr[0], plib.split(':')[1], '', X, Y, [ppins[0][0]], path, inbom=False)); pwr[0] += 1
            elif net.startswith('G:'): lbls.append(label_txt('global_label', net[2:], X, Y, la))
            else: lbls.append(label_txt('label', net[2:], X, Y, la))
        x = sx + wright
        rowh = max(rowh, (y1 - y0) + 15.24)
    hdr = '(kicad_sch\n\t(version 20250114)\n\t(generator "eeschema")\n\t(generator_version "9.0")\n\t(uuid "%s")\n\t(paper "%s")\n\t(title_block\n\t\t(title "%s")\n\t\t(date "2026-11-20")\n\t\t(comment 1 "%s")\n\t)\n\t(lib_symbols\n' % (file_uuid, paper, title, comment)
    body = hdr + ''.join('\t\t' + LIBS[l][0].replace('\n', '\n\t') + '\n' for l in sorted(used)) + '\t)\n'
    body += ''.join(texts) + ''.join(lbls) + ''.join(syms) + '\t(embedded_fonts no)\n)\n'
    pg.write_text(W + '/' + fname, body)
    return len(sheet.parts)

n13 = build(s13, PATH13, S13_FILE_UUID, '[13] - ETHERNET SWITCH', 'KSZ9893RNXI 3-port GbE switch: 2x RJ45 (discrete HX5008NL magnetics), RGMII port 3 to i.MX6, I2C1 management', F13, 1300)
n21 = build(s21, PATH21, S21_UUID, '[21] - PERIPHERALS', 'Qwiic I2C (I2C3), RS485 (UART3, SP3485), DRV8718S-Q1 gate driver (ECSPI1, PWM1-4) with 2x20 power-stage breakout', F21, 2100)
print('sheet13 parts', n13, 'sheet21 parts', n21)
pg.write_json(P + '/new_parts.json', {'s13': [p[:6] for p in s13.parts], 's21': [p[:6] for p in s21.parts]}, indent=1)

# ------------------------------------------------------------------ root: add sheet [21]
rt = pg.read_text(W + '/rex.kicad_sch')
sheet = pg.read_text(P + '/patch_io.py')
blk = re.search(r"sheet = '''(.*?)''' %", sheet, re.S).group(1) % (S21_UUID, ROOT_UUID)
blk = blk.replace('(at 368.3 40.64)', '(at 368.3 81.28)').replace('39.9284', '80.5684').replace('71.7046', '112.3446')
blk = blk.replace('"Sheetname" "IO"', '"Sheetname" "PERIPHERALS"').replace('[20] - IO.kicad_sch', F21).replace('(page "21")', '(page "22")')
i = rt.find('\t(sheet_instances')
rt = rt[:i] + blk + rt[i:]
pg.write_text(W + '/rex.kicad_sch', rt)

# ------------------------------------------------------------------ sheet 20: remove J6 MagJack group
def remove_parts(fname, refs):
    t = pg.read_text(W + '/' + fname)
    root, sp = parse_top(t)
    lp = libpins(root)
    pos = set(); edits = []
    for n, s, e in sp:
        if n[0] == 'symbol' and prop(n, 'Reference') in refs:
            for num, p in sym_pins(n, lp, 0): pos.add(p)
            edits.append((s, e))
    for n, s, e in sp:
        if n[0] in ('label', 'global_label', 'no_connect'):
            a = first(n, 'at')
            if (R(a[1]), R(a[2])) in pos: edits.append((s, e))
        if n[0] == 'symbol' and (prop(n, 'Reference') or '').startswith('#'):
            a = first(n, 'at')
            if (R(a[1]), R(a[2])) in pos: edits.append((s, e))
    for s, e in sorted(edits, reverse=True):
        while s > 0 and t[s - 1] == '\t': s -= 1
        if t[e:e + 1] == '\n': e += 1
        t = t[:s] + t[e:]
    pg.write_text(W + '/' + fname, t)
    return len(edits)
print('sheet20 removed blocks', remove_parts(F20, {'J6', 'C263', 'C264', 'FB9'}))

# ------------------------------------------------------------------ U1 ball labels + I2C1 pull-up DNP
UMAP = {'R4': 'I2C3_SCL', 'T3': 'I2C3_SDA', 'B17': 'UART3_TXD', 'E16': 'UART3_RXD', 'D15': 'RS485_DE',
        'U22': 'ECSPI1_SCLK', 'T20': 'ECSPI1_MOSI', 'V24': 'ECSPI1_MISO', 'W24': 'ECSPI1_SS0',
        'T2': 'MOT_PWM1', 'T25': 'MOT_PWM2', 'C20': 'MOT_PWM3', 'B21': 'MOT_PWM4', 'T22': 'MOT_nSLEEP', 'R23': 'MOT_DRVOFF', 'R24': 'MOT_BRAKE'}
left = dict(UMAP); report = {}
for f in sorted(glob.glob(W + '/*.kicad_sch')):
    t = pg.read_text(f)
    if '(property "Reference" "U1"' not in t: continue
    root, sp = parse_top(t); lp = libpins(root)
    angles = {}
    for ls in find(first(root, 'lib_symbols'), 'symbol'):
        for sub in find(ls, 'symbol'):
            for p in find(sub, 'pin'):
                at = first(p, 'at'); angles[(unq(ls[1]), unq(first(p, 'number')[1]))] = float(at[3]) if len(at) > 3 else 0
    found = {}
    for n, s, e in sp:
        if n[0] == 'symbol' and prop(n, 'Reference') == 'U1':
            at = first(n, 'at'); rot = float(at[3]) if len(at) > 3 else 0
            mir = first(n, 'mirror'); mir = mir[1] if mir else None
            libid = unq((first(n, 'lib_name') or first(n, 'lib_id'))[1])
            for num, p in sym_pins(n, lp, 0):
                if num in left: found[num] = (p, label_angle_for_pin(xform_angle(angles[(libid, num)], rot, mir)))
    if not found: continue
    # pins must be bare (no label/wire there besides no_connect)
    occupied = set()
    for n, s, e in sp:
        if n[0] in ('label', 'global_label', 'hierarchical_label'):
            a = first(n, 'at'); occupied.add((R(a[1]), R(a[2])))
        if n[0] == 'wire':
            for xy in find(first(n, 'pts'), 'xy'): occupied.add((R(xy[1]), R(xy[2])))
    for num, (p, la) in found.items(): assert p not in occupied, ('pin in use', num, f)
    edits = []
    pos = {v[0] for v in found.values()}
    for n, s, e in sp:
        if n[0] == 'no_connect':
            a = first(n, 'at')
            if (R(a[1]), R(a[2])) in pos: edits.append((s, e, ''))
        if n[0] == 'symbol' and prop(n, 'Reference') in ('R46', 'R47'):
            edits.append((s, e, t[s:e].replace('(dnp no)', '(dnp yes)', 1)))
    for s, e, rep in sorted(edits, reverse=True): t = t[:s] + rep + t[e:]
    add = ''.join(label_txt('global_label', left[num], X / 100, Y / 100, la) for num, ((X, Y), la) in found.items())
    i = t.rfind('\n)'); t = t[:i] + '\n' + add + t[i + 1:]
    pg.write_text(f, t)
    report[os.path.basename(f)] = sorted(found)
    for num in found: left.pop(num)
assert not left, left
# R46/R47 may live in a sheet without U1
for f in sorted(glob.glob(W + '/*.kicad_sch')):
    t = pg.read_text(f); root, sp = parse_top(t); ed = []
    for n, s, e in sp:
        if n[0] == 'symbol' and prop(n, 'Reference') in ('R46', 'R47') and '(dnp no)' in t[s:e]:
            ed.append((s, e, t[s:e].replace('(dnp no)', '(dnp yes)', 1)))
    for s, e, rep in sorted(ed, reverse=True): t = t[:s] + rep + t[e:]
    if ed: pg.write_text(f, t); report.setdefault('dnp', []).append(os.path.basename(f))
print('U1 labels', report)

# ------------------------------------------------------------------ add custom symbols to imx6rex.kicad_sym
st = pg.read_text(W + '/imx6rex.kicad_sym')
for blk, nm in ((HX_BLK, 'HX5008NL'), (DRV_BLK, 'DRV8718S')):
    if '(symbol "%s"' % nm not in st:
        b = blk.replace('(symbol "imx6rex:%s"' % nm, '(symbol "%s"' % nm, 1)
        i = st.rfind('\n)'); st = st[:i] + '\n\t' + b + st[i:]
pg.write_text(W + '/imx6rex.kicad_sym', st)
print('ok')
