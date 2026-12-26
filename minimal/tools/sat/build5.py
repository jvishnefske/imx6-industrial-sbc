"""pcbnew: add selected option geometry + gap doglegs to the board.
usage: kpy.sh build.py in.kicad_pcb sol.json opts.json gap.json out.kicad_pcb"""
import sys

import satbuild

satbuild.build(sys.argv, satbuild.half_width)
