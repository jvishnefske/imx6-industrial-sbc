#!/bin/sh
# v7 pipeline: realise + verify a v7 solution (variant F: solve7.py, variant V: solve7v.py).
# usage: WORK=<scratch dir with board_presat.kicad_pcb, pro_presat.kicad_pro, sat/{geo,nets}.json, r3/vipok.json>
#        pipe7.sh SOL.json OPTS.json TAG [SWAPNETS]
#   F options:  (cd $WORK/sat; FLAYER=1 kpy_nb.sh gen7.py B 2 opts7F.json)
#   F solve:    py_sat.sh solve7.py --opts opts7F.json --lanes relaxed --keep keep40.json --out sol_7F.json
#   V solve:    py_sat.sh solve7v.py --opts opts6B.json --lanes relaxed --keep keep40.json --targets A0,A1,... --out sol_7V.json
set -e
T=$(cd "$(dirname "$0")/.." && pwd); M=$(cd "$T/.." && pwd); S=${WORK:?set WORK=<scratch dir>}
KC=${KICAD_CLI:-kicad-cli}; SOLF=$1; OPTF=$2; TAG=$3; SWAPN=${4:-}
cd "$S/sat"
python3 "$T/sat/exactxy.py" $SOLF $OPTF
python3 "$T/sat/gapgeo7.py" $SOLF $OPTF gap_$TAG.json
"$T/kpy.sh" "$T/sat/build7.py" "$S/board_presat.kicad_pcb" $SOLF $OPTF gap_$TAG.json r_$TAG.kicad_pcb 2>&1 | grep -vE 'Warn|swig'
F=$S/sat/full_$TAG; rm -rf $F; mkdir -p $F
( cd "$M"; cp -r *.kicad_sch rex.kicad_dru fp-lib-table sym-lib-table imx6rex.kicad_sym rex.pretty $F/ )
cp r_$TAG.kicad_pcb $F/rex.kicad_pcb
"$T/kpy.sh" "$T/fill.py" $F/rex.kicad_pcb >/dev/null 2>&1
cp "$S/pro_presat.kicad_pro" $F/rex.kicad_pro     # pcbnew save rewrites the project file
$KC pcb drc --severity-all --schematic-parity -o $F/d.rpt $F/rex.kicad_pcb >/dev/null 2>&1
echo "== DRC ($TAG)"; grep -E '^\[' $F/d.rpt | sed 's/\].*/]/' | sort | uniq -c
echo "== check"; SWAP=$SWAPN "$T/kpy.sh" "$T/sat/check7.py" $F/rex.kicad_pcb "$S/board_presat.kicad_pcb" 2>&1 | grep -vE 'Warn|swig' | tail -5
echo "== U1-U2 connectivity"; "$T/kpy.sh" "$T/sat/u1u2conn.py" $F/rex.kicad_pcb nets.json 2>&1 | grep -vE 'Warn|swig'
echo "== channel occupancy"; "$T/kpy.sh" "$T/sat/chancount.py" $F/rex.kicad_pcb 2>&1 | grep -vE 'Warn|swig'
