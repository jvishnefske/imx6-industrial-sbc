#!/bin/sh
# Gerbers + drill files for JLCPCB, zipped: minimal/fab/rex-gerbers.zip
#   minimal/fab/make_gerbers.sh [board.kicad_pcb]
# Zones are refilled on a temporary copy first (the source board is not modified), so the copper
# matches what KiCad DRC checks. Layers: 6 copper, F/B mask, paste, silkscreen, Edge.Cuts.
# Drill: Excellon, mm, PTH and NPTH in separate files, plus drill-map gerbers.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
BOARD=${1:-$HERE/../rex.kicad_pcb}
CLI=${KICAD_CLI:-$(ls -d /nix/store/*-kicad-10.*/bin/kicad-cli 2>/dev/null | head -1)}
[ -x "$CLI" ] || { echo "kicad-cli not found (set KICAD_CLI)" >&2; exit 1; }
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# copy the project files next to the board so rules / net classes / stackup are the same
SRC=$(cd "$(dirname "$BOARD")" && pwd)
NAME=$(basename "$BOARD" .kicad_pcb)
cp "$BOARD" "$TMP/$NAME.kicad_pcb"
for ext in kicad_pro kicad_dru; do [ -f "$SRC/$NAME.$ext" ] && cp "$SRC/$NAME.$ext" "$TMP/"; done

# refill zones (DRC run saves the refilled board); the DRC verdict is printed, not fatal here
"$CLI" pcb drc --refill-zones --save-board --severity-error -o "$TMP/drc.rpt" "$TMP/$NAME.kicad_pcb" >/dev/null 2>&1 || true
grep -E "^\*\* Found" "$TMP/drc.rpt" || true

OUT="$TMP/gerbers"
mkdir -p "$OUT"
LAYERS="F.Cu,In1.Cu,In2.Cu,In3.Cu,In4.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts"
"$CLI" pcb export gerbers --layers "$LAYERS" --subtract-soldermask --no-x2 --no-netlist -o "$OUT/" "$TMP/$NAME.kicad_pcb"
"$CLI" pcb export drill --format excellon --excellon-units mm --excellon-separate-th \
    --generate-map --map-format gerberx2 -o "$OUT/" "$TMP/$NAME.kicad_pcb"

ZIP="$HERE/$NAME-gerbers.zip"
rm -f "$ZIP"
(cd "$OUT" && python3 -c "import sys,zipfile,os; z=zipfile.ZipFile(sys.argv[1],'w',zipfile.ZIP_DEFLATED); [z.write(f) for f in sorted(os.listdir('.'))]; z.close()" "$ZIP")
echo "wrote $ZIP"
python3 -c "import sys,zipfile; [print('  ',i.filename,i.file_size) for i in zipfile.ZipFile(sys.argv[1]).infolist()]" "$ZIP"
