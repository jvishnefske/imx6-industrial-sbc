import json,subprocess,sys
lat,sol,out=sys.argv[1:4]; T=sys.argv[4]
S=json.load(open(sol))['nets']; order=[l.strip() for l in open('nets40.txt') if 'A15' not in l]
ok=[]
for n in order:
    trial=ok+[n]; json.dump({'nets':{k:S[k] for k in trial}},open('_pin_'+lat+'.json','w'))
    r=subprocess.run([T+'/sat/py_sat.sh',T+'/bus/solve_lat.py',lat,'_g_'+lat+'.json','--nets',','.join(trial),'--fix','_pin_'+lat+'.json','--feas','--time','30','--workers','4'],capture_output=True,text=True)
    st=[l for l in r.stderr.splitlines()+r.stdout.splitlines() if l.startswith('status')]
    good=bool(st) and ('FEASIBLE' in st[-1] or 'OPTIMAL' in st[-1]) and 'INFEASIBLE' not in st[-1]
    if good: ok=trial
    else: print('conflict:',n,st[-1] if st else 'nostatus',flush=True)
json.dump({'nets':{k:S[k] for k in ok}},open(out,'w')); print('kept',len(ok))
