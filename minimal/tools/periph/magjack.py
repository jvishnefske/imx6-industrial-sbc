"""MagJack swap (2026-11-21): on sheet [13] replace, per port, RJ45 (BOOMELE) + HX5008NLT + Bob-Smith network
+ 4 separate CT caps with one HanRun HR911130A (integrated 1CT:1CT magnetics, CMC, 4x75R + 1nF/2kV inside).
Keeps refs J6/J8 (and their symbol UUIDs, so the board link survives), keeps one 100n CT cap per port on P1.
usage: kpy.sh magjack.py   (edits minimal/[13] in place; idempotence guard: aborts if T1 is already gone)"""
import sys, re, os
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sch import parse_top, first, prop, unq, R, libpins, sym_pins
from schlib import block_span, sym_pins_from_block, symbol_inst, label_txt, label_angle_for_pin

M = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # this checkout's minimal/
F13 = M + '/[13] - ETHERNET PHY-SchDoc.kicad_sch'
PATH13 = '/374df68c-14cd-4a6f-8fd1-e97fb7118726/3fa318df-d681-43b1-a67c-b41a78e79c51'
t = Path(F13).read_text()
assert '(property "Reference" "T1"' in t, 'already swapped'

# ---------------------------------------------------------------- what goes
PORTS = {1: dict(j='J6', t='T1', ct_keep='C268', ct_drop=('C269', 'C270', 'C271'), bs=('R233', 'R234', 'R235', 'R236'), hv='C272'),
         2: dict(j='J8', t='T2', ct_keep='C273', ct_drop=('C274', 'C275', 'C276'), bs=('R239', 'R240', 'R241', 'R242'), hv='C277')}
DROP = set()
for p in PORTS.values(): DROP |= {p['j'], p['t'], p['hv'], *p['ct_drop'], *p['bs']}

root, sp = parse_top(t)
lp = libpins(root)
keep_at = {}                                    # J6/J8: (x, y, uuid) of the old transformer symbol / old jack uuid
for n, s, e in sp:
    if n[0] != 'symbol': continue
    ref = prop(n, 'Reference')
    for port, p in PORTS.items():
        if ref == p['t']:
            a = first(n, 'at'); keep_at.setdefault(port, {})['xy'] = (float(a[1]), float(a[2]))
        if ref == p['j']:
            keep_at.setdefault(port, {})['uuid'] = unq(first(n, 'uuid')[1])
        if ref == p['ct_keep']:
            keep_at.setdefault(port, {})['ct_pins'] = dict(sym_pins(n, lp))

pos = set(); edits = []
for n, s, e in sp:
    if n[0] == 'symbol' and prop(n, 'Reference') in DROP:
        for num, xy in sym_pins(n, lp): pos.add(xy)
        edits.append((s, e, ''))
for n, s, e in sp:
    if n[0] in ('label', 'global_label', 'no_connect'):
        a = first(n, 'at')
        if (R(a[1]), R(a[2])) in pos: edits.append((s, e, ''))
    if n[0] == 'symbol' and (prop(n, 'Reference') or '').startswith('#'):
        a = first(n, 'at')
        if (R(a[1]), R(a[2])) in pos: edits.append((s, e, ''))
# kept CT cap: its P<n>_TCTA label becomes P<n>_TCT (single common centre tap, pin P1)
for n, s, e in sp:
    if n[0] == 'label':
        nm = unq(n[1])
        for port in PORTS:
            if nm == 'P%d_TCTA' % port:
                edits.append((s, e, t[s:e].replace('"P%d_TCTA"' % port, '"P%d_TCT"' % port, 1)))
# group captions
for n, s, e in sp:
    if n[0] == 'text':
        txt = unq(n[1])
        m = re.match(r'Port (\d): T\d HX5008NLT', txt)
        if m:
            port = int(m.group(1)); j = PORTS[port]['j']
            new = 'Port %d: %s HanRun HR911130A MagJack (LCSC C54408; 1CT:1CT + CMC, 4x75R + 1nF/2kV Bob-Smith inside; common CT on P1, one 100n - deviation from KSZ9893 DS 7.2)' % (port, j)
            edits.append((s, e, t[s:e].replace('"%s"' % txt, '"%s"' % new, 1)))
nrm = sum(1 for x in edits if x[2] == '')
for s, e, rep in sorted(edits, reverse=True):
    if rep == '':
        while s > 0 and t[s - 1] == '\t': s -= 1
        if t[e:e + 1] == '\n': e += 1
    t = t[:s] + rep + t[e:]
t = t.replace('2x RJ45 (discrete HX5008NL magnetics)', '2x HR911130A MagJack (integrated magnetics)')

# ---------------------------------------------------------------- lib_symbols: drop unused, add HR911130A
def drop_lib(t, libid):
    i = t.find('\t\t(symbol "%s"' % libid)
    if i < 0: return t
    i += 2; j = block_span(t, i)
    s = i
    while t[s - 1] == '\t': s -= 1
    if t[j:j + 1] == '\n': j += 1
    return t[:s] + t[j:]
t = drop_lib(t, 'imx6rex:HX5008NL')
t = drop_lib(t, 'Connector:8P8C_LED_Shielded')
L = Path(M + '/imx6rex.kicad_sym').read_text()
i = L.find('\t(symbol "HR911130A"'); i += 1
blk = L[i:block_span(L, i)].replace('(symbol "HR911130A"', '(symbol "imx6rex:HR911130A"', 1)
blk = '\t\t' + blk.replace('\n', '\n\t') + '\n'
i = t.find('\t(lib_symbols\n') + len('\t(lib_symbols\n')
t = t[:i] + blk + t[i:]
pins = sym_pins_from_block(blk.strip())

# ---------------------------------------------------------------- new jacks
add = ''
for port, p in PORTS.items():
    x, y = keep_at[port]['xy']
    nets = {'2': 'P%d_TRXA_P', '3': 'P%d_TRXA_N', '4': 'P%d_TRXB_P', '7': 'P%d_TRXB_N', '5': 'P%d_TRXC_P', '6': 'P%d_TRXC_N',
            '8': 'P%d_TRXD_P', '9': 'P%d_TRXD_N', '1': 'P%d_TCT', '10': 'ETH_CHASSIS', 'SH': 'ETH_CHASSIS',
            '11': 'P%d_LEDG_A', '12': 'SW_LED%d_0', '14': 'P%d_LEDY_A', '13': 'SW_LED%d_1'}
    nets = {k: (v % port if '%d' in v else v) for k, v in nets.items()}
    assert set(nets) == {q[0] for q in pins}, sorted(q[0] for q in pins)
    s = symbol_inst('imx6rex:HR911130A', p['j'], 'HR911130A', 'rex:HR911130A', x, y, [q[0] for q in pins], PATH13, lcsc='C54408',
                    extra={'Note': 'MagJack: MDI0 P2/P3, MDI1 P4/P7, MDI2 P5/P6, MDI3 P8/P9; LED anodes 11 (green), 14 (yellow)'})
    s = re.sub(r'\(uuid "[^"]*"\)', '(uuid "%s")' % keep_at[port]['uuid'], s, count=1)   # keep the board link
    add += s
    for num, px, py, ang in pins:
        add += label_txt('label', nets[num], x + px, y - py, label_angle_for_pin(ang))
i = t.rfind('\t(embedded_fonts no)\n)')
t = t[:i] + add + t[i:]
Path(F13).write_text(t)
print('removed blocks', nrm, 'dropped parts', sorted(DROP), 'jacks at', {k: v['xy'] for k, v in keep_at.items()})
