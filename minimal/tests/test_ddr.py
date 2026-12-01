"""IMX6DQ6SDLHDG Rev.3 Table 2-1: DDR recommendations."""
import re

import pytest

from conftest import fmt

item = pytest.mark.checklist

# Table 2-15: max divider resistor (each of 2) per number of DRAM Vref loads, with its tolerance
VREF_TABLE = {2: [(1210, 0.01), (1540, 0.005), (2320, 0.001)], 4: [(768, 0.01), (1000, 0.005), (1500, 0.001)]}


def dram_kind(board):
    u2 = board.comps['U2']
    names = ' '.join(u2.pinfunc.values())
    if 'VREFCA' in names and 'RESET' in names and 'ZQ' in names:
        return 'DDR3'
    if 'CA0' in names:
        return 'LPDDR2'
    return '?'


@item('2-1.1')
def test_ddr_1_1_zqpad_240r(board):
    """2-1.1: ZQPAD to GND through an external 240 ohm 1% resistor (or two in series summing to 240 ohm +-1 %).
    Checked: value and GND connection. Not checkable: tolerance (not recorded in the schematic fields)."""
    zq = board.u1_pin('ZQPAD')
    pulls = board.pulls(zq.net)
    if [(c.val, d) for c, _, d in pulls] == [(240.0, 'down')]:
        return
    # owner B10 2026-11-30: 240R 1 % as two basic 120R 1 % in series (ZQPAD - R - mid - R - GND, nothing else on mid)
    chains = []
    for c1, mid in board.two_pin(zq.net, ('R',)):
        if board.is_gnd(mid) or c1.val is None:
            continue
        on_mid = board.nodes(mid)
        for c2, end in board.two_pin(mid, ('R',)):
            if c2.ref != c1.ref and board.is_gnd(end) and c2.val is not None and len(on_mid) == 2:
                chains.append((c1.ref, c2.ref, c1.val + c2.val))
    ok = [ch for ch in chains if abs(ch[2] - 240.0) <= 2.4]
    assert len(ok) == 1 and not pulls, f'ZQPAD {board.describe(zq.net)}; series chains {chains}'


@item('2-1.2')
def test_ddr_1_2_dram_vref_half_nvcc(board, pcb):
    """2-1.2: DRAM_VREF = 50% NVCC_DRAM via precision divider sized per Table 2-15 + closely mounted 0.1 uF.
    Checked: divider top to the NVCC_DRAM rail, bottom to GND, equal values, value <= Table 2-15 for the
    number of Vref loads, a 0.1 uF cap on the net within 5 mm (XY) of the DRAM_VREF ball.
    Not checkable: resistor tolerance (not in the schematic)."""
    vref = board.u1_pin('DRAM_VREF')
    nvcc = {p.net for p in board.u1_pins(r'NVCC_DRAM(_\d+)?')}
    assert len(nvcc) == 1, f'NVCC_DRAM on several nets {nvcc}'
    nvcc = nvcc.pop()
    rs = board.two_pin(vref.net, ('R',))
    top = [c for c, o in rs if o == nvcc]
    bot = [c for c, o in rs if board.is_gnd(o)]
    assert len(top) == 1 and len(bot) == 1, f'expected one divider to {nvcc} / GND: {board.describe(vref.net)}'
    assert top[0].val == bot[0].val, f'divider not 50%: {top[0]} / {bot[0]}'
    loads = [(c.ref, p) for c, p in board.nodes(vref.net) if c.kind == 'U' and c.ref != 'U1']
    n = 2 if len(loads) <= 2 else 4
    assert len(loads) <= 4, f'{len(loads)} Vref loads: NXP recommends a tracking regulator above 4 devices'
    limit = max(r for r, _ in VREF_TABLE[n])
    assert top[0].val <= limit, f'{top[0]} larger than Table 2-15 max {limit} ohm for {n} loads ({loads})'
    caps = [(c, f) for c, f in board.caps(vref.net) if f and abs(f - 100e-9) < 1e-12]
    assert caps, f'no 0.1 uF on DRAM_VREF: {board.describe(vref.net)}'
    d = min(pcb.pad_dist(c.ref, 'U1', vref.ball) for c, _ in caps)
    assert d <= 5.0, f'nearest 0.1 uF on DRAM_VREF is {d:.2f} mm from ball {vref.ball}'


@item('2-1.3')
def test_ddr_1_3_dram_reset_pulldown(board):
    """2-1.3: DDR3 DRAM_RESET pulled down with 10 k 5% (LPDDR2: unconnected).
    Checked: DDR3 -> exactly one 10 k pull-down, no pull-up. Tolerance not in schematic (5% suffices)."""
    p = board.u1_pin('DRAM_RESET')
    kind = dram_kind(board)
    pulls = board.pulls(p.net)
    if kind == 'LPDDR2':
        assert board.is_nc(p.net), board.describe(p.net)
        return
    assert [(c.val, d) for c, _, d in pulls] == [(10e3, 'down')], f'DRAM_RESET pulls: {pulls}'


@item('2-1.4')
def test_ddr_1_4_sdcke_pulldown_lpddr2(board):
    """2-1.4: LPDDR2 needs 10 k pull-downs on DRAM_SDCKE0/1; DDR3 does not. Skipped for DDR3 boards."""
    kind = dram_kind(board)
    if kind == 'DDR3':
        cke = [(p.ball, board.short(p.net)) for p in board.u1_pins(r'DRAM_SDCKE[01]')]
        pytest.skip(f'not-applicable: memory is DDR3 (U2 {board.comps["U2"].value} has VREFCA/RESET/ZQ); '
                    f'SDCKE pins {cke}')
    for p in board.u1_pins(r'DRAM_SDCKE[01]'):
        if not board.is_nc(p.net):
            assert any(d == 'down' for _, _, d in board.pulls(p.net)), board.describe(p.net)


DDR3_MAP = [  # (U1 function regex, U2 pin-name regex)
    (r'DRAM_A(\d+)', r'A{0}(/.*)?'), (r'DRAM_SDBA(\d)', r'BA{0}'), (r'DRAM_CAS', r'~\{CAS\}'),
    (r'DRAM_RAS', r'~\{RAS\}'), (r'DRAM_SDWE', r'~\{WE\}'), (r'DRAM_CS0', r'~\{CS\}'), (r'DRAM_SDODT0', r'ODT'),
    (r'DRAM_SDCKE0', r'CKE'), (r'DRAM_RESET', r'~\{RESET\}'),
]


@item('2-1.5')
def test_ddr_1_5_lpddr2_function_mapping(board):
    """2-1.5: LPDDR2 functions on the correct MMDC pads. This board is DDR3, so the DDR3 analogue is checked:
    every used MMDC pad reaches the DDR3 pin of the same function (address/BA/command/CS/ODT/CKE/RESET 1:1;
    clock pair polarity; data bits may swap within a byte lane, but the lane's DQM/DQS must follow it).
    DRAM_A15 may land on an NC ball of a smaller density part."""
    kind = dram_kind(board)
    if kind != 'DDR3':
        pytest.skip(f'memory type {kind}: LPDDR2 mux mapping needs the RM table (not automated)')
    u2 = board.comps['U2']
    by_net = {}
    for pin, net in u2.pins.items():
        by_net.setdefault(net, []).append(re.sub(r'_' + re.escape(pin) + r'$', '', u2.pinfunc[pin]))
    bad = []
    for p in board.u1:
        f = p.func
        if not f.startswith(('DRAM_', '~{DRAM_')) or board.is_nc(p.net):
            continue
        names = by_net.get(p.net, [])
        for ure, dre in DDR3_MAP:
            m = re.fullmatch(ure, f)
            if m:
                want = dre.replace('{0}', m.group(1)) if m.groups() else dre
                if not any(re.fullmatch(want, n) for n in names) and not (f == 'DRAM_A15' and
                                                                       any(n.startswith('NC') for n in names)):
                    bad.append(f'{f}({p.ball}) -> U2 {names}')
    # clock / strobes: P to true pin, N to complement
    for f, want in (('DRAM_SDCLK_1', r'CK'), ('~{DRAM_SDCLK_1}', r'~\{CK\}')):
        p = [q for q in board.u1 if q.func == f][0]
        if not any(re.fullmatch(want, n) for n in by_net.get(p.net, [])):
            bad.append(f'{f} -> {by_net.get(p.net)}')
    # byte lanes
    for lane in range(8):
        dq = [q for q in board.u1 if re.fullmatch(r'DRAM_D(\d+)', q.func) and int(q.func[6:]) // 8 == lane]
        if all(board.is_nc(q.net) for q in dq):
            continue
        lanes = set()
        for q in dq:
            m = [re.fullmatch(r'DQ(\d+)', n) for n in by_net.get(q.net, [])]
            m = [int(x.group(1)) // 8 for x in m if x]
            if not m:
                bad.append(f'{q.func} -> {by_net.get(q.net)}')
            lanes.update(m)
        if len(lanes) != 1:
            bad.append(f'byte {lane} spread over DDR3 lanes {lanes}')
            continue
        side = 'L' if lanes.pop() == 0 else 'U'
        for f, want in ((f'DRAM_DQM{lane}', f'{side}DM'), (f'DRAM_SDQS{lane}', f'{side}DQS'),
                        (f'~{{DRAM_SDQS{lane}}}', f'~{{{side}DQS}}')):
            q = [x for x in board.u1 if x.func == f][0]
            if want not in by_net.get(q.net, []):
                bad.append(f'{f} -> {by_net.get(q.net)} (want {want})')
    assert not bad, 'DDR3 mapping errors:\n' + '\n'.join(bad)
