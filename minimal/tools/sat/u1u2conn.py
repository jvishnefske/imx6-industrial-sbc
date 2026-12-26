"""Per DDR net: is U2's ball in the same copper cluster as U1's ball (KiCad connectivity engine)?
usage: kpy.sh u1u2conn.py board nets.json"""
import pcbnew, sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
b = pcbnew.LoadBoard(pg.path(sys.argv[1])); b.BuildConnectivity(); c = b.GetConnectivity()
NI = pg.read_json(sys.argv[2])
P1 = {p.GetNumber(): p for p in b.FindFootprintByReference('U1').Pads()}
P2 = {p.GetNumber(): p for p in b.FindFootprintByReference('U2').Pads()}
types = [pcbnew.PCB_PAD_T, pcbnew.PCB_TRACE_T, pcbnew.PCB_VIA_T, pcbnew.PCB_ARC_T]
ok, bad = [], []
for n, i in NI.items():
    # the U2 end ball is read from the board (DQ pin swaps move it); nets.json is the fallback
    z = next((p for p in P2.values() if p.GetNetname().split('/')[-1] == n), P2[i['U2'][0]])
    a = P1[i['U1'][0]]
    items = c.GetConnectedItems(a)
    hit = any(it.GetClass() == 'PAD' and it.GetParentFootprint().GetReference() == 'U2' and it.GetNumber() == z.GetNumber()
              for it in [x.Cast() if hasattr(x, 'Cast') else x for x in items])
    (ok if hit else bad).append(n.replace('DRAM_', ''))
print('U1-U2 connected', len(ok), '| open', len(bad), sorted(bad))
