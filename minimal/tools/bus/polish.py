"""Polish a complete lattice solution: re-solve sliding neighbourhoods with the full objective (vias >> corners >>
lateral) while all other nets are pinned and the current solution is the hint (large-neighbourhood search).

usage: python3 polish.py lat.json sol.json out.json [--passes 2] [--width 25] [--time 60]
"""
import json, os, subprocess, sys, argparse, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser()
ap.add_argument('lat'); ap.add_argument('sol'); ap.add_argument('out')
ap.add_argument('--passes', type=int, default=2)
ap.add_argument('--width', type=int, default=25, help='window width in lattice units (0.1 mm)')
ap.add_argument('--time', type=float, default=60)
ap.add_argument('--allow3', default='')
a = ap.parse_args()
LAT, SOL, OUT = pg.path(a.lat), pg.path(a.sol), pg.path(a.out)
ALLOW3, TIME = pg.word(a.allow3), pg.word(a.time)
here = os.path.dirname(os.path.abspath(__file__))
PY = pg.executable(os.path.join(here, '..', 'sat', 'py_sat.sh'))
T = pg.read_json(LAT)['term']
cur = pg.read_json(SOL)
tmp = tempfile.mkdtemp()
PAIRS = [('DRAM_DQS0_P', 'DRAM_DQS0_N'), ('DRAM_DQS1_P', 'DRAM_DQS1_N'), ('DRAM_CLK1_P', 'DRAM_CLK1_N')]


def obj(sol):
    return sol.get('obj')


mid = {n: (T[n]['i1'] + T[n]['i2']) / 2 for n in cur['nets']}
lo, hi = int(min(mid.values())), int(max(mid.values())) + 1
for ps in range(a.passes):
    step = a.width // 2
    for x0 in range(lo - step, hi, step):
        sub = [n for n in cur['nets'] if x0 <= mid[n] < x0 + a.width]
        for p_, q_ in PAIRS:
            if (p_ in sub) != (q_ in sub):
                sub = list(set(sub) | {p_, q_})
        if not sub:
            continue
        pin = {n: p for n, p in cur['nets'].items() if n not in sub}
        fp = os.path.join(tmp, 'pin.json'); hp = os.path.join(tmp, 'hint.json'); op = os.path.join(tmp, 'out.json')
        pg.write_json(fp, {'nets': pin}); pg.write_json(hp, cur)
        r = subprocess.run([PY, os.path.join(here, 'solve_lat.py'), LAT, op, '--time', TIME, '--nets',
                            ','.join(sorted(cur['nets'])), '--fix', fp, '--hint', hp, '--allow3', ALLOW3], capture_output=True, text=True)
        st = [l for l in r.stderr.splitlines() if l.startswith('status')]
        if r.returncode == 0 and os.path.exists(op):
            new = pg.read_json(op)
            if len(new['nets']) == len(cur['nets']):
                old_o = cur.get('obj'); cur = new
                print(f'pass {ps} window {x0}: {len(sub)} nets  obj {old_o} -> {new["obj"]:.0f} ({st[-1] if st else ""})', flush=True)
                pg.write_json(OUT, cur)
                continue
        print(f'pass {ps} window {x0}: {len(sub)} nets  no improvement ({st[-1] if st else r.returncode})', flush=True)
pg.write_json(OUT, cur)
print('final obj', cur.get('obj'))
