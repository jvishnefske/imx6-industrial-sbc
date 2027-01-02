"""Incremental hybrid solve: add nets one at a time (earlier nets stay free but hinted), keep a net if the model
stays feasible within the time limit, otherwise record it as blocked.

usage: python3 incremental.py lat.json order.txt outdir [--step-time 60] [--seed sol.json]
  order.txt: one net per line (or comma-separated groups to add together, e.g. a diff pair)
"""
import os, subprocess, sys, time, argparse
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser()
ap.add_argument('lat'); ap.add_argument('order'); ap.add_argument('outdir')
ap.add_argument('--step-time', type=float, default=60)
ap.add_argument('--seed')
ap.add_argument('--local', type=int, default=0, help='pin accepted nets farther than this (lattice units) from the new net window')
ap.add_argument('--allow3', default='')
ap.add_argument('--midvia', action='store_true')
ap.add_argument('--extra', default='')
ap.add_argument('--workers', default='20', help='CP-SAT workers per step solve')
a = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__))
PY = pg.executable(os.path.join(here, '..', 'sat', 'py_sat.sh'))
LAT, OUTDIR = pg.path(a.lat), pg.directory(a.outdir)
ALLOW3, WORKERS = pg.word(a.allow3), pg.word(a.workers)
os.makedirs(OUTDIR, exist_ok=True)
with pg.open_file(a.order) as f:
    groups = [pg.word(l.strip()).split(',') for l in f if l.strip() and not l.startswith('#')]
acc, blocked = [], []
# solo solutions (each net alone) seed the hints for nets not yet accepted
solo_dir = os.path.join(OUTDIR, 'solo'); os.makedirs(solo_dir, exist_ok=True)
allnets = [n for g in groups for n in g]
procs = []
for g in groups:
    out = os.path.join(solo_dir, '_'.join(n.replace('DRAM_', '') for n in g) + '.json')
    if os.path.exists(out):
        continue
    procs.append(subprocess.Popen([PY, os.path.join(here, 'solve_lat.py'), LAT, out, '--time', '40', '--workers', '4',
                                   '--nets', ','.join(g)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    if len(procs) >= 5:
        procs.pop(0).wait()
for p_ in procs:
    p_.wait()
solo = {}
for f in os.listdir(solo_dir):
    for n, p_ in pg.read_json(os.path.join(solo_dir, f))['nets'].items():
        solo[n] = p_
print('solo hints', len(solo), 'of', len(allnets), flush=True)


def merged_hint(cur, path):
    H = {'nets': dict(solo)}
    if cur:
        H['nets'].update(pg.read_json(cur)['nets'])
    pg.write_json(path, H)
    return path
cur = pg.path(a.seed) if a.seed else None
if cur:
    acc = sorted(pg.read_json(cur)['nets'])
LOG = os.path.join(OUTDIR, 'incremental.log')
def log_line(msg):
    with pg.open_file(LOG, 'a') as f:
        f.write(msg + '\n')
for k, g in enumerate(groups):
    g = [n for n in g if n not in acc]
    if not g:
        continue
    trial = acc + g
    out = os.path.join(OUTDIR, f'step{k:02d}.json')
    T = pg.read_json(LAT)['term']
    def attempt(margin, base_pad, tlim):
        cmd = [PY, os.path.join(here, 'solve_lat.py'), LAT, out, '--time', pg.word(tlim), '--feas', '--workers', WORKERS, '--nets', ','.join(trial), '--allow3', ALLOW3] + (['--midvia'] if a.midvia else [])
        cmd += ['--hint', merged_hint(cur, os.path.join(OUTDIR, 'hint.json'))]
        if cur and margin is not None:
            win = lambda n: (min(T[n]['i1'], T[n]['i2']) - base_pad, max(T[n]['i1'], T[n]['i2']) + base_pad)
            gw = [win(n) for n in g]
            near = lambda n: any(not (win(n)[0] > hi + margin or lo > win(n)[1] + margin) for lo, hi in gw)
            pin = {n: p_ for n, p_ in pg.read_json(cur)['nets'].items() if not near(n)}
            if pin:
                fp = os.path.join(OUTDIR, 'pin.json'); pg.write_json(fp, {'nets': pin})
                cmd += ['--fix', fp]
        if os.path.exists(out):
            os.remove(out)
        r = subprocess.run(cmd, capture_output=True, text=True)
        st = [l for l in r.stderr.splitlines() if l.startswith('status')]
        return (r.returncode == 0 and os.path.exists(out)), (st[-1] if st else '')
    t0 = time.time()
    ok, st1 = attempt(5, 0, 60)                       # tight neighbourhood first
    tier = 'tight'
    if not ok and a.local:
        ok, st1 = attempt(a.local, 20, a.step_time); tier = 'wide'
    st = [st1 + f' [{tier}]']
    msg = f"{k:02d} +{','.join(n.replace('DRAM_', '') for n in g)}: {'OK' if ok else 'BLOCKED'} {st[-1] if st else ''} ({time.time() - t0:.0f}s) total {len(trial) if ok else len(acc)}"
    print(msg, flush=True); log_line(msg)
    if ok:
        acc, cur = trial, out
    else:
        blocked += g
pg.write_json(os.path.join(OUTDIR, 'result.json'), {'accepted': acc, 'blocked': blocked, 'solution': cur}, indent=1)
print('accepted', len(acc), 'blocked', blocked)
