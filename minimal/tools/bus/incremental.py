"""Incremental hybrid solve: add nets one at a time (earlier nets stay free but hinted), keep a net if the model
stays feasible within the time limit, otherwise record it as blocked.

usage: python3 incremental.py lat.json order.txt outdir [--step-time 60] [--seed sol.json]
  order.txt: one net per line (or comma-separated groups to add together, e.g. a diff pair)
"""
import json, os, subprocess, sys, time, argparse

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
PY = os.path.join(here, '..', 'sat', 'py_sat.sh')
os.makedirs(a.outdir, exist_ok=True)
groups = [l.strip().split(',') for l in open(a.order) if l.strip() and not l.startswith('#')]
acc, blocked = [], []
# solo solutions (each net alone) seed the hints for nets not yet accepted
solo_dir = os.path.join(a.outdir, 'solo'); os.makedirs(solo_dir, exist_ok=True)
allnets = [n for g in groups for n in g]
procs = []
for g in groups:
    out = os.path.join(solo_dir, '_'.join(n.replace('DRAM_', '') for n in g) + '.json')
    if os.path.exists(out):
        continue
    procs.append(subprocess.Popen([PY, os.path.join(here, 'solve_lat.py'), a.lat, out, '--time', '40', '--workers', '4',
                                   '--nets', ','.join(g)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    if len(procs) >= 5:
        procs.pop(0).wait()
for p_ in procs:
    p_.wait()
solo = {}
for f in os.listdir(solo_dir):
    for n, p_ in json.load(open(os.path.join(solo_dir, f)))['nets'].items():
        solo[n] = p_
print('solo hints', len(solo), 'of', len(allnets), flush=True)


def merged_hint(cur, path):
    H = {'nets': dict(solo)}
    if cur:
        H['nets'].update(json.load(open(cur))['nets'])
    json.dump(H, open(path, 'w'))
    return path
cur = a.seed
if cur:
    acc = sorted(json.load(open(cur))['nets'])
log = open(os.path.join(a.outdir, 'incremental.log'), 'a')
for k, g in enumerate(groups):
    g = [n for n in g if n not in acc]
    if not g:
        continue
    trial = acc + g
    out = os.path.join(a.outdir, f'step{k:02d}.json')
    T = json.load(open(a.lat))['term']
    def attempt(margin, base_pad, tlim):
        cmd = [PY, os.path.join(here, 'solve_lat.py'), a.lat, out, '--time', str(tlim), '--feas', '--workers', a.workers, '--nets', ','.join(trial), '--allow3', a.allow3] + (['--midvia'] if a.midvia else [])
        cmd += ['--hint', merged_hint(cur, os.path.join(a.outdir, 'hint.json'))]
        if cur and margin is not None:
            win = lambda n: (min(T[n]['i1'], T[n]['i2']) - base_pad, max(T[n]['i1'], T[n]['i2']) + base_pad)
            gw = [win(n) for n in g]
            near = lambda n: any(not (win(n)[0] > hi + margin or lo > win(n)[1] + margin) for lo, hi in gw)
            pin = {n: p_ for n, p_ in json.load(open(cur))['nets'].items() if not near(n)}
            if pin:
                fp = os.path.join(a.outdir, 'pin.json'); json.dump({'nets': pin}, open(fp, 'w'))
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
    print(msg, flush=True); log.write(msg + '\n'); log.flush()
    if ok:
        acc, cur = trial, out
    else:
        blocked += g
json.dump(dict(accepted=acc, blocked=blocked, solution=cur), open(os.path.join(a.outdir, 'result.json'), 'w'), indent=1)
print('accepted', len(acc), 'blocked', blocked)
