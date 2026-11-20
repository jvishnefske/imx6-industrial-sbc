"""Draw every feature generator on a scratch canvas for visual review, and run the exact clearance check.

usage: kpy_geo.sh gallery.py out.png
"""
import sys, math
from PIL import Image, ImageDraw
import features as F

COL = {'B': (70, 130, 255), 'I1': (240, 190, 40), 'I4': (210, 90, 220), 'F': (230, 60, 60)}
tiles = []

# 1 dog-bones in all four directions + via-in-pad
f = F.Feature('escapes')
for k, d in enumerate(('NE', 'NW', 'SE', 'SW')):
    f = f + F.dogbone(f'n{k}', (1.0 + 1.6 * k, 1.0), d)
f = f + F.via_in_pad('vip', (7.4, 1.0))
tiles.append(('dog-bone NE/NW/SE/SW + via-in-pad', f, [(1.0 + 1.6 * k, 1.0) for k in range(4)] + [(7.4, 1.0)]))

# 2 comb fan-in from a staggered ball row to a 0.2 mm bus, then neck-down
nets = [f'c{k}' for k in range(6)]
terms = [(0.8 + 0.8 * k, 0.6 + (0.8 if k % 2 else 0)) for k in range(6)]
slots = [2.5 + 0.2 * k for k in range(6)]
f = F.comb(nets, terms, 3.6, slots, 'I1', w=0.076)
yb = f.y_bus
for n, sx in zip(nets, slots):
    f = f + F.neckdown(n, 'I1', (sx, yb), (sx, 5.0), 0.076, 0.1)
tiles.append(('comb fan-in (0.076) + neck-down to 0.1 bus', f, terms))

# 3 bus with a 45 deg shift (concentric mitred corners) and a pair inside
nets = ['a0', 'a1', 'P', 'N', 'a2', 'a3']
spine = [(3.0, 0.3), (3.0, 1.5), (5.0, 3.5), (5.0, 5.0)]
f = F.bus(nets, spine, 'I4', pitch=0.2, w=0.1, pairs=[('P', 'N')], pair_pitch=0.25)
tiles.append(('bus 45 deg shift, pitch 0.2, pair at 0.25', f, []))

# 4 bus-wide meander
f = F.bus_meander([f'm{k}' for k in range(5)], 'I1', 2.0, 0.3, 1.0, 2.0)
tiles.append(('bus-wide meander (lanes stay parallel)', f, []))

# 5 single-ended trombone + coupled pair meander
f = F.trombone('t', 'I4', 1.5, 0.3, 0.6, 0.3, 3) + F.pair_meander('dP', 'dN', 'I1', 5.0, 0.3, 0.6, 0.35, 3)
tiles.append(('trombone (45 deg bumps) + coupled pair meander', f, []))

# 6 diagonal pair breakout with skew wiggle on the shorter member
fb, skew0, skew1 = F.pair_breakout_diag('DQS_P', 'DQS_N', (2.0, 1.0), (2.8, 1.0), 'SE', run=2.5, layer='I1')
tiles.append((f'diagonal pair breakout + wiggle: skew {skew0*1000:+.0f} -> {skew1*1000:+.0f} um', fb,
              [(2.0, 1.0), (2.8, 1.0)]))

S, PAD, TW, TH = 90, 30, 8.0, 5.6        # px/mm
cols = 3; rows = math.ceil(len(tiles) / cols)
img = Image.new('RGB', (cols * int(TW * S) + PAD, rows * int(TH * S + 30) + PAD), (18, 18, 22))
dr = ImageDraw.Draw(img)
bad_all = []
for k, (title, f, balls) in enumerate(tiles):
    ox = PAD + (k % cols) * int(TW * S); oy = PAD + (k // cols) * int(TH * S + 30)
    dr.text((ox, oy - 18), title, fill=(220, 220, 220))
    dr.rectangle([ox, oy, ox + int(TW * S) - 20, oy + int(TH * S)], outline=(60, 60, 70))
    for bx, by in balls:
        r = 0.175 * S
        dr.ellipse([ox + bx * S - r, oy + by * S - r, ox + bx * S + r, oy + by * S + r], fill=(110, 110, 110))
    for t in f.tracks:
        dr.line([ox + t.x1 * S, oy + t.y1 * S, ox + t.x2 * S, oy + t.y2 * S], fill=COL.get(t.layer, (200, 200, 200)),
                width=max(1, int(t.w * S)))
    for v in f.vias:
        r = v.d / 2 * S
        dr.ellipse([ox + v.x * S - r, oy + v.y * S - r, ox + v.x * S + r, oy + v.y * S + r], outline=(255, 255, 255), width=2)
    bad = F.check([f])
    bad_all.append((title, len(bad)))
    dr.text((ox + 4, oy + int(TH * S) - 16), f'clearance violations: {len(bad)}', fill=(120, 220, 120) if not bad else (255, 90, 90))
img.save(sys.argv[1])
for t, b in bad_all:
    print(f'{b:3d} violations  {t}')
