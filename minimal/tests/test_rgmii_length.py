"""RGMII routed length matching, i.MX6 ENET (U1) <-> Ethernet switch / PHY (RTL8363NB-VB on this board since B8a 2026-11-30).

RGMII is source synchronous: each direction has its own clock (TXC from the MAC, RXC from the PHY) and the data /
control lines (TD[3:0] + TX_CTL, RD[3:0] + RX_CTL) are sampled on both clock edges. The skew budget between clock and
data of one direction is set by the RGMII v2.0 specification (HP, 2002): at the transmitter TskewT = -500..+500 ps
(data to clock), at the receiver TskewR = 1.0..2.6 ns, the 1.5-2 ns clock delay coming either from the PCB (long clock
trace, RGMII v1.3) or from an internal delay (RGMII-ID, v2.0). On this board the delay is internal: the i.MX6 ENET
has no RGMII internal delay, so both directions are delayed in the RTL8363NB-VB (extension port 1 RGMII TX / RX clock
delay registers, set by the realtek-smi driver: phy-mode rgmii-id), and the PCB only has to keep clock and data together.
PCB rule tested (design target): every data / control line within +-50 mil (1.27 mm) of its own clock,
i.e. |L(data) - L(clock)| <= 50 mil (about +-8 ps on FR-4 stripline, small against the +-500 ps TskewT budget).
The IMX6DQ6SDLHDG has no RGMII length rule (only: do not cross reference-plane gaps), so the target is ours.

Length model = the one of test_ddr_length.py: the shortest connected path through the net's tracks / arcs plus via
barrels (stackup distance), from the U1 ball to the PHY pin. Series resistors (22R clock terminations, any populated
R <= 100 ohm) are walked through: the length is the sum of the net segments on both sides (resistor body not counted).
Pull resistors and other stubs are off the path and not counted. Groups come from the U1 ball functions
(RGMII_TD0..3 / TX_CTL / TXC and RGMII_RD0..3 / RX_CTL / RXC), not from net names.
"""
import json
import re

import pytest

from test_ddr_length import MIL, Router, mm

MATCH = 50 * MIL          # +-50 mil, data / control to the clock of the same direction
GROUPS = {
    'TX': ('RGMII_TXC', ['RGMII_TD0', 'RGMII_TD1', 'RGMII_TD2', 'RGMII_TD3', 'RGMII_TX_CTL']),
    'RX': ('RGMII_RXC', ['RGMII_RD0', 'RGMII_RD1', 'RGMII_RD2', 'RGMII_RD3', 'RGMII_RX_CTL']),
}
SERIES_MAX = 100.0


class Rgmii:
    """U1 RGMII ball -> PHY pin routed length, through series resistors"""

    def __init__(self, board, router):
        self.board, self.router = board, router
        self.sig = {}
        for p in board.u1:
            if board.is_nc(p.net, populated=True):
                continue
            for a in board._alts(p.func):
                if re.fullmatch(r'RGMII_(TD\d|RD\d|TX_CTL|RX_CTL|TXC|RXC)', a):
                    self.sig[a] = (p.ball, p.net)
        self.len, self.chain, self.phy = {}, {}, {}
        for f, (ball, net) in self.sig.items():
            self.len[f], self.chain[f], self.phy[f] = self._walk(net, f'U1.{ball}', set())

    def _walk(self, net, entry, seen):
        """(mm or None, [net segments], phy pin) from pad `entry` on `net` to the far IC pin"""
        seen = seen | {net}
        for c, pin in self.board.nodes(net):
            if c.kind == 'U' and c.ref != 'U1':
                l, _ = self.router.path(net, entry, f'{c.ref}.{pin}')
                return l, [(self.board.short(net), l)], f'{c.ref}.{pin}'
        for c, pin in self.board.nodes(net):
            if c.kind != 'R' or len(c.pins) != 2 or c.val is None or c.val > SERIES_MAX:
                continue
            (opin, onet), = [(p, n) for p, n in c.pins.items() if p != pin]
            if onet in seen or self.board.is_power(onet) or self.board.is_nc(onet):
                continue
            l1, _ = self.router.path(net, entry, f'{c.ref}.{pin}')
            l2, segs, phy = self._walk(onet, f'{c.ref}.{opin}', seen)
            if phy is None:
                continue
            tot = None if l1 is None or l2 is None else l1 + l2
            return tot, [(self.board.short(net), l1), (c.ref, 0.0)] + segs, phy
        return None, [], None


@pytest.fixture(scope='module')
def rgmii(board, pcb, kicad_out):
    raw = json.loads((kicad_out / 'pcb.json').read_text())
    if 'routing' not in raw or not raw.get('stackup_z'):
        pytest.skip('needs-measurement: pcb_dump.py output has no routing / stackup data')
    r = Rgmii(board, Router(raw))
    if not r.sig:
        pytest.skip('not-applicable: RGMII pads unused')
    return r


def _fmt(r, f):
    l = r.len[f]
    segs = ' + '.join(f'{n} {v:.3f}' if v is not None else f'{n} open' for n, v in r.chain[f] if not re.match(r'R\d', n)
                      ) if r.chain[f] else 'no PHY reached'
    return f'{f.replace("RGMII_", "")}={"open" if l is None else f"{l:.3f}"} ({segs})'


@pytest.mark.parametrize('grp', list(GROUPS), ids=lambda g: g)
def test_rgmii_len_match(rgmii, grp):
    """RGMII v2.0 source-synchronous skew: TD[3:0] + TX_CTL to TXC, RD[3:0] + RX_CTL to RXC, each within +-50 mil
    of its clock (clock delay internal: RTL8363NB RGMII delay registers)."""
    clk, data = GROUPS[grp]
    present = [f for f in [clk] + data if f in rgmii.sig]
    if clk not in rgmii.sig:
        pytest.skip(f'not-applicable: {clk} unconnected')
    opened = [f for f in present if rgmii.len[f] is None]
    assert not opened, f'{grp}: not routed U1 -> PHY: {[_fmt(rgmii, f) for f in opened]}'
    lc = rgmii.len[clk]
    worst = max((f for f in present if f != clk), key=lambda f: abs(rgmii.len[f] - lc))
    dev = rgmii.len[worst] - lc
    spread = max(rgmii.len[f] for f in present) - min(rgmii.len[f] for f in present)
    table = '; '.join(_fmt(rgmii, f) for f in present)
    msg = (f'{grp}: worst {worst.replace("RGMII_", "")} {dev:+.3f} mm ({dev / MIL:+.1f} mil) vs {clk.replace("RGMII_", "")} '
           f'{mm(lc)}, tolerance +-{MATCH / MIL:.0f} mil ({MATCH:.3f} mm); group spread {mm(spread)}; PHY '
           f'{sorted({rgmii.phy[f].split(".")[0] for f in present})}. Lengths mm: {table}')
    print(msg)
    assert abs(dev) <= MATCH + 1e-6, msg
