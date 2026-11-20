#!/bin/sh
# Verify a realized DDR board on a full project copy: zone fill, DRC with schematic parity, check8, U1-U2
# connectivity, channel occupancy, lengths.
# usage: verify_board.sh board.kicad_pcb schematic_dir out_dir [REQ3 nets, comma, short names]
#   schematic_dir: directory with the *.kicad_sch to check parity against (minimal/ or a swapped copy)
set -e
T=$(cd "$(dirname "$0")/.." && pwd); M=$(cd "$T/.." && pwd)
BRD=$1; SCH=$2; F=$3; REQ3=${4:-}
KC=${KICAD_CLI:-kicad-cli}
rm -rf "$F"; mkdir -p "$F"
( cd "$M"; cp -r rex.kicad_dru fp-lib-table sym-lib-table imx6rex.kicad_sym rex.pretty "$F/" )
cp "$SCH"/*.kicad_sch "$F/"
cp "$BRD" "$F/rex.kicad_pcb"
"$T/kpy.sh" "$T/fill.py" "$F/rex.kicad_pcb" >/dev/null 2>&1
( cd "$M/.." && git show HEAD:minimal/rex.kicad_pro ) > "$F/rex.kicad_pro"     # pcbnew saves rewrite the project
$KC pcb drc --severity-all --schematic-parity -o "$F/d.rpt" "$F/rex.kicad_pcb" >/dev/null 2>&1
echo "== DRC"; grep -E '^\[' "$F/d.rpt" | sed 's/\].*/]/' | sort | uniq -c
echo "== bottom side (U1 + U2 only, hand assembly)"
if "$T/kpy.sh" "$T/periph/check_bottom.py" "$F/rex.kicad_pcb" > "$F/bottom.txt" 2>&1; then BOTTOM_FAIL=; else BOTTOM_FAIL=1; fi
grep -vE 'Warn|swig|leak' "$F/bottom.txt"
echo "== edge connectors (mate outward, front flush)"
if "$T/kpy.sh" "$T/periph/check_edges.py" "$F/rex.kicad_pcb" > "$F/edges.txt" 2>&1; then EDGE_FAIL=; else EDGE_FAIL=1; fi
grep -vE 'Warn|swig|leak|Debug' "$F/edges.txt"
echo "== check8"; ( cd "$T/sat/data" && REQ3=$REQ3 "$T/kpy.sh" "$T/sat/check8.py" "$F/rex.kicad_pcb" 2>&1 | grep -vE 'Warn|swig|leak' | tail -6 )
echo "== U1-U2 connectivity"; "$T/kpy.sh" "$T/sat/u1u2conn.py" "$F/rex.kicad_pcb" "$T/sat/data/nets.json" 2>&1 | grep -vE 'Warn|swig|leak'
echo "== channel occupancy"; "$T/kpy.sh" "$T/sat/chancount.py" "$F/rex.kicad_pcb" 2>&1 | grep -vE 'Warn|swig|leak'
echo "== lengths"; "$T/kpy.sh" "$T/ddr_lenrpt.py" "$F/rex.kicad_pcb" --json "$F/len.json" 2>&1 | grep -vE 'Warn|swig|leak' | tail -12
if [ -n "${BOTTOM_FAIL:-}" ]; then echo "FAIL: parts other than U1/U2 on the bottom side"; exit 1; fi
if [ -n "${EDGE_FAIL:-}" ]; then echo "FAIL: edge connector not facing outward / not flush"; exit 1; fi
