#!/bin/sh
# v6 pipeline: v5 rules + slotted 2-track BGA channels and via rows (gen6.py).
# usage: WORK=<scratch dir with board_presat.kicad_pcb, pro_presat.kicad_pro> (inputs geo.json, nets.json, vipok.json are
#        copied from data/ into $WORK/sat and $WORK/r3; geo.json is extract.py output of the pre-route board)
#        pipe5.sh MODE(A|B) LANES(relaxed|strict) TAG
#   A = assumed capacity model (virtual rules: 2 tracks between lands, 3 between vias) -> solve + channel report only
#   B = real JLC rules (0.076 escape tracks in BGA fields) -> solve, realise, DRC, check
set -e
T=$(cd "$(dirname "$0")/.." && pwd); M=$(cd "$T/.." && pwd); S=${WORK:?set WORK=<scratch dir>}
KC=${KICAD_CLI:-kicad-cli}; MODE=$1; LANES=$2; TAG=$3
mkdir -p "$S/sat" "$S/r3"; cp -n "$T/sat/data/geo.json" "$T/sat/data/nets.json" "$S/sat/"; cp -n "$T/sat/data/vipok.json" "$S/r3/"
cd "$S/sat"
if [ "$MODE" = A ]; then PITCH=0.152; CV=0.238; else PITCH=0.18; CV=0.35; fi
[ -f opts6$MODE.json ] || "$T/kpy_nb.sh" "$T/sat/gen6.py" $MODE 2 opts6$MODE.json
"$T/sat/py_sat.sh" "$T/sat/solve5.py" --opts opts6$MODE.json --lanes $LANES --time 900 --pitch $PITCH --cv $CV --out sol_$TAG.json
python3 "$T/sat/chan.py" sol_$TAG.json opts6$MODE.json
[ "$MODE" = A ] && exit 0
python3 "$T/sat/exactxy.py" sol_$TAG.json opts6B.json      # exact slot coordinates for the gap realiser
python3 "$T/sat/gapgeo.py" sol_$TAG.json opts6B.json gap_$TAG.json
"$T/kpy.sh" "$T/sat/build5.py" "$S/board_presat.kicad_pcb" sol_$TAG.json opts6B.json gap_$TAG.json r_$TAG.kicad_pcb 2>&1 | grep -vE 'Warn|swig'
F=$S/sat/full_$TAG; rm -rf $F; mkdir -p $F
( cd "$M"; cp -r *.kicad_sch rex.kicad_dru fp-lib-table sym-lib-table imx6rex.kicad_sym rex.pretty $F/ )
cp r_$TAG.kicad_pcb $F/rex.kicad_pcb
"$T/kpy.sh" "$T/fill.py" $F/rex.kicad_pcb >/dev/null 2>&1
cp "$S/pro_presat.kicad_pro" $F/rex.kicad_pro     # pcbnew save rewrites the project file
$KC pcb drc --severity-all --schematic-parity -o $F/d.rpt $F/rex.kicad_pcb >/dev/null 2>&1
echo "== DRC ($TAG)"; grep -E '^\[' $F/d.rpt | sed 's/\].*/]/' | sort | uniq -c
echo "== check"; "$T/kpy.sh" "$T/sat/check5.py" $F/rex.kicad_pcb "$S/board_presat.kicad_pcb" 2>&1 | grep -vE 'Warn|swig' | tail -3
echo "== U1-U2 connectivity"; "$T/kpy.sh" "$T/sat/u1u2conn.py" $F/rex.kicad_pcb nets.json 2>&1 | grep -vE 'Warn|swig'
echo "== channel occupancy"; "$T/kpy.sh" "$T/sat/chancount.py" $F/rex.kicad_pcb 2>&1 | grep -vE 'Warn|swig'
