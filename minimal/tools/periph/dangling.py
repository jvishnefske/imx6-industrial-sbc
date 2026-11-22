"""Remove dangling track ends (KiCad connectivity: an end that touches nothing) of nets matching a regex, repeatedly.

usage: kpy dangling.py BOARD.kicad_pcb NET_REGEX
"""
import re
import sys

import pcbnew

pcb, rx = sys.argv[1], re.compile(sys.argv[2])
b = pcbnew.LoadBoard(pcb)
total = 0
while True:
    b.BuildConnectivity()
    c = b.GetConnectivity()
    rm = [t for t in b.GetTracks() if t.GetClass() == 'PCB_TRACK' and rx.fullmatch(t.GetNetname().split('/')[-1])
          and c.TestTrackEndpointDangling(t, False)]
    if not rm:
        break
    for t in rm:
        b.Delete(t)
    total += len(rm)
pro = pcb[:-10] + '.kicad_pro'
keep = open(pro, 'rb').read()
pcbnew.SaveBoard(pcb, b, True)
open(pro, 'wb').write(keep)
print('dangling tracks removed', total)
