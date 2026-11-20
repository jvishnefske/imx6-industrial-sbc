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

## Min-via pass and geometric realization (follow-up)

New tools:
- `build_model.py --move`: via sites blocked only by small top-side passives become usable, each tagged with the parts that must move.
- `solve_topo.py`: lexicographic objective routed > nets with 3 vias > parts moved > vias > lateral. Optional per-net via limits. Reach slack, cell size and gap track width come from model params (`REACH_PT`, `REACH_GAP`, `CELL`, `W_GAPTRK`).
- `lns_minvia.py`: LNS that keeps every net routed and removes 3-via nets, then straightens. It repairs the seed via the assumption core.
- `hybrid_solve.py`: keeps an existing routed set fixed and solves only the rest.
- `remap.py` / `remap_x.py`: carry a solution to another model, by geometry or by realized positions.
- `realize.py`: positions via LP (order, pitch, ≤45° per line, pairs at 0.25 mm), then vertical/45° shapes with shapely clearance checks against fixed copper. Options:
  - `--keep`: keep routed nets as obstacles;
  - `--drop`: clean-subset rounds;
  - `--dumpx`: write positions.
- `swap_writeback.py`: U2 DQ swaps to sheet [04] labels.
- `verify_board.sh`: full-project DRC + check8 + connectivity + channels + lengths.
- `../sat/check8.py`: pad-snap connectivity, swap-aware U2 end, `REQ3` rule.

Results on the f4f61d9 / 8330bfd board (`results/`):

| Plan | Topology | Realized clean |
|---|---|---|
| Min-via, strict seed (`sol_minvia_strict50.json`) | **50/50, all exactly 2 vias, no parts moved, no swaps** | 12 nets |
| Min-via, 3-via seed | 50/50 with 2 three-via nets | — |
| Hybrid: committed 40 fixed + 10 new (`sol_hybrid50.json`) | 50/50, 4 three-via nets (A0, A3 + existing A1, A4) | 40, none of the 10 new |

Why realization fails:
- **Loose reach.** The model checks 45° reach between cells with 0.08–0.19 mm slack, not between exact positions. The solved orders then force lateral moves steeper than 45° (≈20 mm total overrun on the strict plan).
- **Diagonal pitch.** Diagonal bundles need √2 × pitch, which the model doesn't account for.
- **Kept nets.** Their real copper doesn't sit where the model's cells assume.
- **Tighter model too slow.** Exact reach (`REACH_GAP=0`, `REACH_PT=0.10`, `CELL=0.4`) accepts only 19 nets of the realized seed, and re-solving the rest at full size is too slow for the LNS.
