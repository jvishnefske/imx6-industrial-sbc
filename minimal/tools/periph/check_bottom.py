"""Hard check: bottom side = U1 (i.MX6) and U2 (DDR3) only (hand assembly; JLCPCB SMT is top-only).
Fails if any other footprint is on B.Cu, or if any B.Paste / B.Mask opening belongs to anything but U1/U2.
B.Silkscreen may hold only U1/U2 items plus board-level text (board ID).
usage: kpy.sh check_bottom.py board.kicad_pcb   (exit 1 on failure)"""
import sys
import pcbnew

ALLOWED = {'U1', 'U2'}
b = pcbnew.LoadBoard(sys.argv[1])
errs = []
top = bot = 0
for f in b.GetFootprints():
    ref = f.GetReference()
    if f.IsFlipped():
        bot += 1
        if ref not in ALLOWED: errs.append('footprint on bottom: %s' % ref)
    else:
        top += 1
        for p in f.Pads():
            if p.IsOnLayer(pcbnew.B_Paste) and ref not in ALLOWED:
                errs.append('B.Paste opening: %s pad %s' % (ref, p.GetNumber()))
            if p.IsOnLayer(pcbnew.B_Mask) and ref not in ALLOWED and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                errs.append('B.Mask opening (SMD): %s pad %s' % (ref, p.GetNumber()))
        for g in f.GraphicalItems():
            if g.GetLayer() in (pcbnew.B_Paste, pcbnew.B_Mask): errs.append('bottom paste/mask graphic in %s' % ref)
            if g.GetLayer() == pcbnew.B_SilkS and ref not in ALLOWED: errs.append('bottom silk in %s' % ref)
for d in b.GetDrawings():
    if d.GetLayer() in (pcbnew.B_Paste, pcbnew.B_Mask): errs.append('board-level bottom paste/mask item')
print('footprints: top %d, bottom %d (%s)' % (top, bot, ', '.join(sorted(f.GetReference() for f in b.GetFootprints() if f.IsFlipped()))))
if errs:
    print('FAIL bottom-side check:'); [print('  ' + e) for e in errs[:50]]
    sys.exit(1)
print('PASS bottom side = U1 + U2 only; no other B.Paste/B.Mask/B.Silk items')
