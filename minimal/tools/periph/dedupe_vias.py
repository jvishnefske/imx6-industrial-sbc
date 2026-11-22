"""Remove duplicate vias (same net, same position); keeps the first. usage: kpy dedupe_vias.py BOARD.kicad_pcb"""
import sys
import pcbnew
pcb = sys.argv[1]; b = pcbnew.LoadBoard(pcb); seen, rm = set(), []
for t in b.GetTracks():
    if t.GetClass() == 'PCB_VIA':
        k = (t.GetNetname(), t.GetPosition().x, t.GetPosition().y)
        (rm.append(t) if k in seen else seen.add(k))
for t in rm:
    b.Delete(t)
pro = pcb[:-10] + '.kicad_pro'; keep = open(pro, 'rb').read(); pcbnew.SaveBoard(pcb, b, True); open(pro, 'wb').write(keep)
print('duplicate vias removed', len(rm))
