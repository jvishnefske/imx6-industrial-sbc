"""Write U2 DQ pin swaps back to sheet [04]: rename the local label on each swapped U2 pin's wire.

usage: python3 swap_writeback.py sheet04.kicad_sch swaps.json
  swaps.json: {"<U2 ball>": ["<old net>", "<new net>"], ...} (realize.py report 'swaps')
All edits are applied at once by span, so names never clash mid-swap.
"""
import sys, os, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'periph'))
from sch import parse_top, find, first, prop, unq, R, libpins, sym_pins    # the s-expression helpers of periph/
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

F, SW = sys.argv[1], pg.read_json(sys.argv[2])
text = pg.read_text(F); root, spans = parse_top(text); lp = libpins(root)
wires, labels, pins = [], [], collections.defaultdict(list)
for node, s, e in spans:
    k = node[0]
    if k == 'wire':
        xy = find(first(node, 'pts'), 'xy'); wires.append(((R(xy[0][1]), R(xy[0][2])), (R(xy[1][1]), R(xy[1][2]))))
    elif k in ('label', 'global_label', 'hierarchical_label'):
        a = first(node, 'at'); labels.append((k, unq(node[1]), (R(a[1]), R(a[2])), s, e))
    elif k == 'symbol':
        ref = prop(node, 'Reference')
        for n, p in sym_pins(node, lp): pins[p].append((ref, n))
def onseg(p, w):
    (x1, y1), (x2, y2) = w; x, y = p
    return (x2 - x1) * (y - y1) == (y2 - y1) * (x - x1) and min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2)
def group(p0):
    pts = {p0}; ws = set(); ch = True
    while ch:
        ch = False
        for i, w in enumerate(wires):
            if i in ws: continue
            if any(onseg(p, w) for p in pts): ws.add(i); pts |= {w[0], w[1]}; ch = True
    return ws, pts
u2 = {n: p for p, lst in pins.items() for ref, n in lst if ref == 'U2'}
edits = []
for ball, (old, new) in SW.items():
    ws, pts = group(u2[ball])
    labs = [l for l in labels if l[2] == u2[ball] or any(onseg(l[2], wires[i]) for i in ws)]
    assert len(labs) == 1 and labs[0][0] == 'label', (ball, labs)
    k, name, p, s, e = labs[0]
    assert name == old, (ball, name, old)
    blk = text[s:e]; assert blk.startswith('(label "%s"' % old)
    edits.append((s, e, blk.replace('(label "%s"' % old, '(label "%s"' % new, 1)))
    print(ball, old, '->', new)
for s, e, blk in sorted(edits, reverse=True): text = text[:s] + blk + text[e:]
pg.write_text(F, text); print('labels edited', len(edits))
