"""Find a minimal set of routed nets that blocks a target net (deletion filter).  Nets in the candidate list are
treated as fixed copper only when 'kept'; the target is routed alone with the given concessions.
usage: python3 blockset.py brd.json TARGET CAND1,CAND2,... [--extra-free X,Y] [--conc]"""
import json, os, subprocess, sys, argparse
ap = argparse.ArgumentParser(); ap.add_argument('brd'); ap.add_argument('target'); ap.add_argument('cand')
ap.add_argument('--conc', action='store_true'); ap.add_argument('--tmp', default='/tmp')
a = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__)); T = os.path.join(here, '..')
nets = os.path.join(T, 'sat', 'data', 'nets.json')
cand = a.cand.split(',')
def feasible(fixed):
    free = [c for c in cand if c not in fixed] + [a.target]
    env = dict(os.environ, FREE_NETS=','.join(free), BAND_LAYERS='B,I1,I4', REF_KEEP='0.3')
    lat = os.path.join(a.tmp, 'bs_lat.json'); out = os.path.join(a.tmp, 'bs_sol.json')
    subprocess.run([os.path.join(T, 'kpy_geo.sh'), os.path.join(here, 'lattice.py'), a.brd, nets, lat], env=env, capture_output=True)
    n = 'DRAM_' + a.target
    cmd = [os.path.join(T, 'sat', 'py_sat.sh'), os.path.join(here, 'solve_lat.py'), lat, out, '--nets', n, '--feas', '--time', '60', '--workers', '8']
    if a.conc: cmd += ['--gapB', n, '--midvia', '--maxvia', n + ':4', '--relax-escape', n, '--win', '50']
    r = subprocess.run(cmd, capture_output=True, text=True)
    st = [l for l in r.stderr.splitlines() if l.startswith('status')]
    return bool(st) and 'INFEASIBLE' not in st[-1]
print('all fixed feasible?', feasible(cand), flush=True)
print('none fixed feasible?', feasible([]), flush=True)
blk = list(cand)
for c in list(blk):
    trial = [x for x in blk if x != c]
    if not feasible(trial):
        blk = trial                       # still blocked without c -> c not needed
print('minimal blocking set:', blk)
