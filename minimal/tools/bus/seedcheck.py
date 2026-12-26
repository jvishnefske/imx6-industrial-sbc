import subprocess, sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
# usage: seedcheck.py lat.json sol.json out.json TOOLS_DIR   (run in the dir holding nets40.txt; writes _pin_/_g_ files there)
lat,sol,out=(pg.path(x) for x in sys.argv[1:4]); T=pg.path(sys.argv[4])
PY,SOLVE=pg.executable(T+'/sat/py_sat.sh'),pg.path(T+'/bus/solve_lat.py')
PIN,GUESS=pg.path('_pin_'+sys.argv[1]+'.json'),pg.path('_g_'+sys.argv[1]+'.json')
S=pg.read_json(sol)['nets']
with pg.open_file('nets40.txt') as f: order=[l.strip() for l in f if 'A15' not in l]
ok=[]
for n in order:
    trial=ok+[n]; pg.write_json(PIN, {'nets':{k:S[k] for k in trial}})
    r=subprocess.run([PY,SOLVE,lat,GUESS,'--nets',pg.word(','.join(trial)),'--fix',PIN,'--feas','--time','30','--workers','4'],capture_output=True,text=True)
    st=[l for l in r.stderr.splitlines()+r.stdout.splitlines() if l.startswith('status')]
    good=bool(st) and ('FEASIBLE' in st[-1] or 'OPTIMAL' in st[-1]) and 'INFEASIBLE' not in st[-1]
    if good: ok=trial
    else: print('conflict:',n,st[-1] if st else 'nostatus',flush=True)
pg.write_json(out, {'nets':{k:S[k] for k in ok}}); print('kept',len(ok))
