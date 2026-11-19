#!/bin/sh
# usage: pipe.sh sol.json opts.json tag
set -e
# WORK: scratch dir holding board_presat.kicad_pcb + pro_presat.kicad_pro (pre-route baseline)
T=$(cd "$(dirname "$0")/.." && pwd); M=$(cd "$T/.." && pwd); S=${WORK:?set WORK=<scratch dir>}; mkdir -p $S/sat; KC=/nix/store/xz4g4r0pc88r7dd7awjcbaay1xdp7m7p-kicad-base-10.0.8/bin/kicad-cli
cd "$T/sat"
python3 gapgeo.py $1 $2 $S/sat/gap_$3.json
$T/kpy.sh build.py $S/board_presat.kicad_pcb $1 $2 $S/sat/gap_$3.json $S/sat/r_$3.kicad_pcb 2>&1 | grep -vE 'Warn|swig'
F=$S/sat/full_$3; rm -rf $F; mkdir -p $F
( cd $M; cp -r *.kicad_sch rex.kicad_dru fp-lib-table sym-lib-table imx6rex.kicad_sym rex.pretty $F/ )
cp $S/sat/r_$3.kicad_pcb $F/rex.kicad_pcb
$T/kpy.sh $T/fill.py $F/rex.kicad_pcb >/dev/null 2>&1
cp $S/pro_presat.kicad_pro $F/rex.kicad_pro
$KC pcb drc --severity-all --schematic-parity -o $F/d.rpt $F/rex.kicad_pcb >/dev/null 2>&1
echo "== DRC ($3)"; grep -E '^\[' $F/d.rpt | sed 's/\].*/]/' | sort | uniq -c
echo "== check"; $T/kpy.sh check.py $F/rex.kicad_pcb $S/board_presat.kicad_pcb 2>&1 | grep -vE 'Warn|swig' | tail -3
