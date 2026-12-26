"""Plot CP-SAT solve time vs model size from bench.py output, with a power-law fit (log-log
least squares on runs solved to optimality) and Pearson r. Runs that hit the time limit are drawn
as hollow markers at the limit (their true time is longer) and excluded from the fit.
usage: python3 plot_bench.py bench.json out.png [--x cp_constraints]"""
import json, sys, math, argparse
from PIL import Image, ImageDraw, ImageFont
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser(); ap.add_argument('bench'); ap.add_argument('out'); ap.add_argument('--x', default='cp_constraints'); ap.add_argument('--model', default='exp')
a = ap.parse_args()
rows = [r for r in pg.read_json(a.bench) if r.get(a.x) and r.get('solve_s')]
solved = [r for r in rows if r['status'] == 'OPTIMAL']
capped = [r for r in rows if r['status'] != 'OPTIMAL']

def pearson(xs, ys):
    n = len(xs); mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys)); sxx = sum((x - mx) ** 2 for x in xs); syy = sum((y - my) ** 2 for y in ys)
    b = sxy / sxx; return b, my - b * mx, sxy / math.sqrt(sxx * syy)
lx = [math.log10(r[a.x]) for r in solved]; ly = [math.log10(max(r['solve_s'], 1e-3)) for r in solved]
b, c, r_log = pearson(lx, ly)                       # log10 t = c + b log10 C   ->  t = 10^c * C^b
_, _, r_lin = pearson([r[a.x] for r in solved], [r['solve_s'] for r in solved])
be, ce, r_exp = pearson([r[a.x] for r in solved], ly)   # log10 t = ce + be C  ->  t = 10^ce * 10^(be C)
fit = dict(exponent=b, coef=10 ** c, r_loglog=r_log, r2_loglog=r_log ** 2, r_linear=r_lin, n=len(solved),
           exp_log10_intercept=ce, exp_log10_slope=be, r_semilog=r_exp, r2_semilog=r_exp ** 2,
           doubling_constraints=math.log10(2) / be)
EXP = a.model == 'exp'

# ---- drawing (light theme, single y axis, log-log) ----
SURF, INK, INK2, GRID = (252, 252, 251), (11, 11, 11), (82, 81, 78), (228, 227, 222)
C1, C2 = (42, 120, 214), (235, 104, 52)            # series-1 blue (solved), series-2 orange (time limit)
W, H, L, R, T, B = 1400, 900, 120, 60, 150, 110
im = Image.new('RGB', (W, H), SURF); d = ImageDraw.Draw(im)
def font(sz, bold=False):
    for f in (('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'),):
        try: return ImageFont.truetype(f, sz)
        except Exception: pass
    return ImageFont.load_default()
f_t, f_s, f_a, f_l = font(26, True), font(17), font(15), font(16)
allx = [r[a.x] for r in rows]; ally = [r['solve_s'] for r in rows]
x0, x1 = 10 ** math.floor(math.log10(min(allx))), 10 ** math.ceil(math.log10(max(allx)))
if EXP: x0, x1 = 0, (int(max(allx) * 1.08 / 50000) + 1) * 50000
y0, y1 = 10 ** math.floor(math.log10(max(min(ally), 0.01))), 10 ** math.ceil(math.log10(max(ally) * 1.2))
def X(v):
    if EXP: return L + (v - x0) / (x1 - x0) * (W - L - R)
    return L + (math.log10(v) - math.log10(x0)) / (math.log10(x1) - math.log10(x0)) * (W - L - R)
def Y(v): return H - B - (math.log10(v) - math.log10(y0)) / (math.log10(y1) - math.log10(y0)) * (H - T - B)
xt = range(x0, x1 + 1, 50000) if EXP else [10 ** e for e in range(int(math.log10(x0)), int(math.log10(x1)) + 1)]
for v in xt:
    d.line([(X(v), T), (X(v), H - B)], fill=GRID, width=1)
    d.text((X(v), H - B + 10), '{:,}'.format(v), fill=INK2, font=f_a, anchor='ma')
for e in range(int(math.log10(y0)), int(math.log10(y1)) + 1):
    d.line([(L, Y(10 ** e)), (W - R, Y(10 ** e))], fill=GRID, width=1)
    lab = '%g s' % 10 ** e
    d.text((L - 10, Y(10 ** e)), lab, fill=INK2, font=f_a, anchor='rm')
d.line([(L, H - B), (W - R, H - B)], fill=INK2, width=1)
d.text((L + (W - L - R) / 2, H - 45), ('Model size: CP-SAT constraints' + ('' if EXP else ' (log scale)')) if a.x == 'cp_constraints' else a.x,
       fill=INK2, font=f_s, anchor='ma')
d.text((30, T - 30), 'Solve time, route phase (log scale)', fill=INK2, font=f_s)
# regression line over the solved range
xs = [r[a.x] for r in solved]
p0, p1 = min(xs), max(allx)
def model(v):
    return 10 ** (ce + be * v) if EXP else fit['coef'] * v ** fit['exponent']
pts = [(X(v), Y(model(v))) for v in [p0 * (p1 / p0) ** (i / 60) for i in range(61)]]
pts = [p for p in pts if T <= p[1] <= H - B]
for i in range(0, len(pts) - 1, 2):                 # dashed: extrapolation beyond the solved range is a projection
    d.line([pts[i], pts[i + 1]], fill=INK2, width=2)
for r in solved:
    cx, cy = X(r[a.x]), Y(r['solve_s']); rr = 6
    d.ellipse([cx - rr - 2, cy - rr - 2, cx + rr + 2, cy + rr + 2], fill=SURF); d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=C1)
for r in capped:
    cx, cy = X(r[a.x]), Y(r['solve_s']); rr = 7
    d.ellipse([cx - rr - 2, cy - rr - 2, cx + rr + 2, cy + rr + 2], fill=SURF); d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=C2, width=3)
    d.text((cx, cy - 14), '%d nets' % r['nets'], fill=INK2, font=f_a, anchor='md')
# direct labels for a few solved points (smallest, largest)
for r in sorted(solved, key=lambda r: r[a.x])[:1] + sorted(solved, key=lambda r: r[a.x])[-1:]:
    d.text((X(r[a.x]) + 12, Y(r['solve_s'])), '%d nets' % r['nets'], fill=INK2, font=f_a, anchor='lm')
# title, subtitle, legend
d.text((L, 28), 'CP-SAT solve time vs model size (DDR topological router)', fill=INK, font=f_t)
if EXP:
    eq = 'Exponential fit: log10 t = %.3f + %.3g·C   r = %.3f (R² = %.3f)   time doubles every %s constraints   [power law: r = %.3f]' % (
        ce, be, r_exp, r_exp ** 2, '{:,.0f}'.format(fit['doubling_constraints']), r_log)
else:
    eq = 't = %.3g · C^%.2f    r = %.3f (log-log, n = %d solved runs)    r = %.3f on linear axes' % (
        fit['coef'], fit['exponent'], fit['r_loglog'], fit['n'], fit['r_linear'])
d.text((L, 66), eq, fill=INK2, font=f_s)
lx0 = L; ly0 = 104
d.ellipse([lx0, ly0 - 6, lx0 + 12, ly0 + 6], fill=C1); d.text((lx0 + 20, ly0), 'Solved to optimality (used in fit)', fill=INK, font=f_l, anchor='lm')
lx1 = lx0 + 330
d.ellipse([lx1, ly0 - 7, lx1 + 14, ly0 + 7], outline=C2, width=3); d.text((lx1 + 22, ly0), 'Hit the time limit (true time is longer)', fill=INK, font=f_l, anchor='lm')
lx2 = lx1 + 360
d.line([(lx2, ly0), (lx2 + 10, ly0)], fill=INK2, width=2); d.line([(lx2 + 16, ly0), (lx2 + 26, ly0)], fill=INK2, width=2)
d.text((lx2 + 34, ly0), 'Exponential fit' if EXP else 'Power-law fit', fill=INK, font=f_l, anchor='lm')
im.save(pg.path(a.out))
pg.write_json(a.out.rsplit('.', 1)[0] + '_fit.json', fit, indent=1)
print(json.dumps(fit, indent=1))
