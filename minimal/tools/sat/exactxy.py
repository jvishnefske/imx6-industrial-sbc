"""Replace the solver's 0.01 mm-quantised XA/XB with the exact option coordinates (slots sit at x.x83 / x.x17).
usage: python3 exactxy.py sol.json opts.json"""
import json, sys
SOL = json.load(open(sys.argv[1])); O = json.load(open(sys.argv[2]))['opts']
for k in SOL['sel']:
    o = O[k]
    if o['side'] == 'U1': SOL['XA'][o['net']] = o['xA']
    else: SOL['XB'][o['net']] = o['xB']
json.dump(SOL, open(sys.argv[1], 'w')); print('exact XA/XB for', len(SOL['routed']), 'nets')
