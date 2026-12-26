"""Render a topological solution (route plan) to PNGs: combined and one per layer.
usage: kpy.sh render_plan.py geo.json model.json solution.json out_prefix [title]"""
import sys, os
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(__file__))
from plan_geom import sketch
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

GEO, MOD, SOL, OUT = sys.argv[1:5]; TITLE = sys.argv[5] if len(sys.argv) > 5 else ''
geo = pg.read_json(GEO); M = pg.read_json(MOD); S = pg.read_json(SOL)
nets, cong, vias = sketch(M, S)
X0, X1, Y0, Y1, SC = 92.5, 113.5, 103.6, 130.2, 40
W, H = int((X1 - X0) * SC), int((Y1 - Y0) * SC) + 30
COL = {'B': (70, 130, 255), 'I1': (240, 190, 40), 'I4': (210, 90, 220)}
ddr = set(M['nets'])
def px(x, y): return ((x - X0) * SC, (y - Y0) * SC)
try: font = ImageFont.truetype('DejaVuSans.ttf', 11)
except Exception: font = ImageFont.load_default()

def draw(layers, fname):
    im = Image.new('RGB', (W, H), (18, 18, 22)); d = ImageDraw.Draw(im)
    for p in geo['pads']:
        if p['ref'] in ('U1', 'U2') and X0 < p['x'] < X1 and Y0 < p['y'] < Y1:
            x, y = px(p['x'], p['y']); r = 0.175 * SC
            d.ellipse([x - r, y - r, x + r, y + r], fill=(90, 90, 95))
    for v in geo['vias']:
        if v['net'] in ddr or not (X0 < v['x'] < X1 and Y0 < v['y'] < Y1): continue
        x, y = px(v['x'], v['y']); r = v['d'] / 2 * SC
        d.ellipse([x - r, y - r, x + r, y + r], outline=(60, 170, 80), width=2)
    for n, pts in nets.items():
        for a, b in zip(pts[:-1], pts[1:]):
            l = a['out_layer']
            if l not in layers: continue
            d.line([px(a['x'], a['y']), px(b['x'], b['y'])], fill=COL[l], width=3)
    for v in vias:
        x, y = px(v['x'], v['y']); r = 0.175 * SC
        d.ellipse([x - r, y - r, x + r, y + r], outline=(255, 255, 255), width=2)
    d.text((6, H - 22), '%s  layers: %s   B=blue  In1=yellow  In4=purple  white=via' % (TITLE, '+'.join(layers)),
           fill=(220, 220, 220), font=font)
    im.save(pg.path(fname))

draw(['B', 'I1', 'I4'], OUT + '_all.png')
for l in ('B', 'I1', 'I4'): draw([l], OUT + '_%s.png' % l)
print('rendered', OUT)
