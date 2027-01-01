"""Every board tool refuses file arguments outside this checkout and the system temp dir (tools/pathguard.py).

Each case runs the real script with its positional arguments pointing outside (OUTSIDE = /etc/hostname) and
checks that it stops with pathguard's refusal before it reads, writes or runs anything. KiCad's pcbnew and kopt
are the stand-ins from fakes/ (a refused run never reaches them)."""
import os

import pytest

from toolharness import OUTSIDE

O = OUTSIDE
CASES = {
    'fab/attach3d.py': [O],
    'fab/make_cpl.py': [O],
    'tools/ddr_lenrpt.py': [O],
    'tools/bus/addnets.py': [O, O, O, 'DRAM_D0'],
    'tools/bus/blockset.py': [O, 'D0', 'D1,D2'],
    'tools/bus/busroute.py': [O],
    'tools/bus/dumpboard.py': [O],
    'tools/bus/fieldmod.py': [O, O, O],
    'tools/bus/geom_prep.py': [O],
    'tools/bus/geomopt.py': [O],
    'tools/bus/incremental.py': [O, O, O],
    'tools/bus/lattice.py': [O, O, O],
    'tools/bus/metrics.py': [O],
    'tools/bus/polish.py': [O, O, O],
    'tools/bus/regularize.py': [O, O, O],
    'tools/bus/seedcheck.py': [O, O, O, O],
    'tools/bus/solve_lat.py': [O, O],
    'tools/bus/tune.py': [O, O, O],
    'tools/periph/dangling.py': [O],
    'tools/periph/decap.py': [O],
    'tools/periph/dedupe_vias.py': [O],
    'tools/periph/gen_periph.py': [O],
    'tools/periph/motor_bus.py': [O],
    'tools/periph/motor_fpc.py': [O],
    'tools/periph/motor_hbridge.py': [O],
    'tools/periph/motor_out6.py': [O],
    'tools/periph/motor_trim.py': [O],
    'tools/periph/net_pour.py': [O],
    'tools/periph/place_front.py': [O],
    'tools/periph/plane_vias.py': [O],
    'tools/periph/silk.py': [O],
    'tools/periph/update_pcb.py': [O],
    'tools/periph/widen.py': [O, 'DRAM_.*', '0.1'],
    'tools/sat/build.py': [O, O, O, O, O],
    'tools/sat/build5.py': [O, O, O, O, O],
    'tools/sat/build7.py': [O, O, O, O, O],
    'tools/sat/chan.py': [O],
    'tools/sat/diag5.py': [O],
    'tools/sat/exactxy.py': [O],
    'tools/sat/extract.py': [O],
    'tools/sat/gapgeo.py': [O],
    'tools/sat/gapgeo7.py': [O],
    'tools/sat/u1u2conn.py': [O],
    'tools/silk/silkpro.py': [O],
    'tools/topo/augment.py': [O, O, O],
    'tools/topo/bench.py': [O, O],
    'tools/topo/blockers.py': [O, O, O],
    'tools/topo/build_model.py': [O, O, O],
    'tools/topo/encode_route.py': [O],
    'tools/topo/export_sketch.py': [O],
    'tools/topo/hybrid_solve.py': [O, O, O],
    'tools/topo/lns_minvia.py': [O, O, O],
    'tools/topo/plot_bench.py': [O, O],
    'tools/topo/realize.py': [O, O, O, O],
    'tools/topo/remap.py': [O],
    'tools/topo/remap_x.py': [O],
    'tools/topo/render_plan.py': [O, O, O, O],
    'tools/topo/solve_topo.py': [O, O],
    'tools/topo/swap_writeback.py': [O, O],
    'tools/topo/verify.py': [O, O],
}


@pytest.mark.parametrize('script', sorted(CASES))
def test_outside_paths_are_refused(script, run_tool, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        run_tool(script, *CASES[script])
    assert os.listdir(tmp_path) == [], 'the refused run left files behind'
