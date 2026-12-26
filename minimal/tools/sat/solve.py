"""CP-SAT: maximum routable DDR nets under <=2 vias, monotone, planar-per-layer gap, local geometric conflicts.
usage: py_sat.sh solve.py [--lanes strict|relaxed] [--time 120] [--out sol.json]

solve.py was the same model as solve5.py with the gap-via to track centre distance fixed at 0.35 mm, which is
solve5.py's --cv default; it now runs solve5.py (same options, same output).
"""
import os
import runpy

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'solve5.py'), run_name='__main__')
