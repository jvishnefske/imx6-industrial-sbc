"""Replace the solver's 0.01 mm-quantised XA/XB with the exact option coordinates (slots sit at x.x83 / x.x17).
usage: python3 exactxy.py sol.json opts.json"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
SOL = pg.read_json(sys.argv[1]); O = pg.read_json(sys.argv[2])['opts']
for k in SOL['sel']:
    o = O[k]
    if o['side'] == 'U1': SOL['XA'][o['net']] = o['xA']
    else: SOL['XB'][o['net']] = o['xB']
pg.write_json(sys.argv[1], SOL); print('exact XA/XB for', len(SOL['routed']), 'nets')
