#!/bin/sh
# Hybrid DDR router pipeline: lattice solution -> board -> verify; then LP geometry -> board -> verify; images.
# usage: WORK=<scratch dir> pipe_bus.sh sol.json tag
#   WORK must hold board_prebus.kicad_pcb (pre-route baseline), brd.json (dumpboard.py of it), lat.json (lattice.py).
set -e
B=$(cd "$(dirname "$0")" && pwd); T=$(cd "$B/.." && pwd); M=$(cd "$T/.." && pwd)
W=${WORK:?set WORK}; SOL=$1; TAG=$2
export KICAD_CLI=${KICAD_CLI:-kicad-cli}
"$T/kpy_geo.sh" "$B/build_lat.py" "$W/board_prebus.kicad_pcb" "$W/lat.json" "$SOL" "$W/r_$TAG.kicad_pcb" 2>&1 | grep -vE 'Warn|swig|leak|destructor' || true
echo "=== lattice geometry ($TAG)"
sh "$T/topo/verify_board.sh" "$W/r_$TAG.kicad_pcb" "$M" "$W/v_$TAG" 2>&1 | sed -n '/== DRC/,/== U1-U2/p'
"$T/kpy_geo.sh" "$B/geom_prep.py" "$W/brd.json" "$T/sat/data/nets.json" "$SOL" "$W/bnd_$TAG.json" 2>&1 | grep -vE 'Warn|swig|leak' || true
"$T/sat/py_sat.sh" "$B/geomopt.py" "$SOL" "$W/bnd_$TAG.json" "$W/lp_$TAG.json" > "$W/lp_$TAG.stats" 2>&1 || cat "$W/lp_$TAG.stats"
"$T/kpy_geo.sh" "$B/build_lat.py" "$W/board_prebus.kicad_pcb" "$W/lat.json" "$W/lp_$TAG.json" "$W/rlp_$TAG.kicad_pcb" 2>&1 | grep -vE 'Warn|swig|leak|destructor' || true
echo "=== LP geometry ($TAG)"
sh "$T/topo/verify_board.sh" "$W/rlp_$TAG.kicad_pcb" "$M" "$W/vlp_$TAG" 2>&1 | sed -n '/== DRC/,/== U1-U2/p'
