"""Remove duplicate vias (same net, same position); keeps the first. usage: kpy dedupe_vias.py BOARD.kicad_pcb"""
import sys
import pcbnew
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
pcb = pg.path(sys.argv[1]); b = pcbnew.LoadBoard(pcb); seen, rm = set(), []
for t in b.GetTracks():
    if t.GetClass() == 'PCB_VIA':
        k = (t.GetNetname(), t.GetPosition().x, t.GetPosition().y)
        (rm.append(t) if k in seen else seen.add(k))
for t in rm:
    b.Delete(t)
pg.save_board(pcbnew, pcb, b)
print('duplicate vias removed', len(rm))
