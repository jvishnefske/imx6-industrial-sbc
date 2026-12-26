"""v7 board build: option geometry + gap legs (layer per segment) + swap vias.
usage: kpy.sh build7.py in.kicad_pcb sol.json opts.json gap.json out.kicad_pcb"""
import sys

import pcbnew

import satbuild

satbuild.build(sys.argv, satbuild.half_width, gap_layer_per_segment=True, swap_vias=True,
               layers={**satbuild.LAYERS, 'F': pcbnew.F_Cu})
