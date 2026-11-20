# Topological DDR router (CP-SAT, no geometry in the solve)

Routes are vertical/45° only and strictly monotone U1 → U2, so every route crosses every horizontal
cut line once. The topology of a solution is, per cut line, the gap (free interval, cut into ≤0.6 mm
cells) or point (ball / via site / pass-through) each net occupies, plus the left-to-right order.

Constraints:
- **Continuity:** unit flow from each net's U1 ball to one U2 ball.
- **Capacity:** per gap, depending on whether a boundary point holds nothing, a track or a via.
- **Planarity:** order is preserved between lines for nets whose segments share a layer.
- **Reach:** 45°, with pad-touch slack.
- **Walls:** fixed copper spanning two lines can't be crossed.
- **Via budget.**
- **Pairs:** coupled through the gap, nothing between P and N.
- **Lanes:** optional lane-on-one-layer.
- **DQ swaps:** bits 1–7 swap within a lane, bit 0 is fixed, and whole lanes may swap.

Pipeline (`WORK` = scratch dir, `KPY` = ../kpy.sh, `PY` = ../sat/py_sat.sh; OR-Tools and pcbnew can't share a process):

```
KPY ../sat/extract.py snapshot.kicad_pcb geo.json             # board geometry
python3 build_model.py geo.json ../sat/data/nets.json model.json [extra_sites.json]
PY test_topo.py                                                 # synthetic unit tests
python3 encode_route.py geo.json model.json fixed.json          # an existing route as fixed states (validation)
PY solve_topo.py model.json sol.json --vias 2 --lane strict --swaps 1 [--fix fixed.json] [--hint base.json]
PY augment.py model.json base.json sol.json --vias 2 --lane strict --swaps 1   # LNS (needed at full size)
python3 verify.py model.json sol.json --vias 2 --lane strict    # independent check
PY blockers.py model.json sol.json out.json --vias 2 --lane strict   # why the unrouted nets fail
KPY render_plan.py geo.json model.json sol.json img            # PNGs (all + per layer)
KPY export_sketch.py snapshot.kicad_pcb model.json sol.json plan.kicad_pcb   # User.1-4 route-plan sketch
PY bench.py model.json bench.json ; KPY plot_bench.py bench.json chart.png   # time vs model size
```

Results (snapshot f4f61d9):

| Variant | Routed | Via budget | Notes |
|---|---|---|---|
| Strict, lane on one layer | **49/50** | ≤2 vias | D8 left: its U1 B.Cu escape channel at y = 109.6 is full |
| 3-via variant | **50/50** | 39 nets at 2 vias, 11 at 3 | |

See `results/`.
