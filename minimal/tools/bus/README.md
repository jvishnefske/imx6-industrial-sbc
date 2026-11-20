# Hybrid bus router (DDR3 U1 <-> U2)

Topology-first routing with exact geometry. Every rule is a linear or lattice constraint, so a solution is
DRC-clean against fixed copper by construction.

| Stage | Tool | What it does |
|---|---|---|
| 1. Exact lattice tables | `lattice.py` (kpy_geo) | Checks every 0.1 mm lattice segment (B/In1/In4), every 0.5 mm gap-band move and every via node against the real fixed copper with shapely. Applies clearance 0.09, hole clearance 0.2 and the field/gap widths. |
| 2. Topology + coarse geometry | `solve_lat.py` (py_sat, CP-SAT) | One node per row per net, vertical or 45 deg steps only, monotone. Picks the layer per step and the vias (only in the via zones or as VIPs). Applies the exact net-to-net lattice spacing rules, the B.Cu escape rule and diff-pair coupling across the gap. Objective: 3-via nets >> vias >> geometric corners >> lateral. |
| 2b. Incremental solve | `incremental.py` | Adds nets one at a time. Earlier nets stay free (hinted), new nets are hinted from their solo solution, and repair-hint is on. Reports blocked nets. |
| 3. Continuous geometry | `geom_prep.py` + `geomopt.py` (GLOP LP) | Exact swept-box bounds per step and via intervals. The LP keeps each step's class (vertical / full 45 / partial gap move), so it can't add corners. It minimises the max length per matched group, then lateral, jogs, pitch below 0.2 and pair-pitch deviation. Reports skew deficits for meandering. |
| 4. Build | `build_lat.py` (pcbnew) | Rips up DDR signal copper, keeping the F.Cu terminator stubs and their VIPs. Writes tracks (0.076 in fields, 0.1 in the gap) and vias (0.35/0.15). |
| Verify | `../topo/verify_board.sh` | DRC with schematic parity, check8, U1-U2 connectivity, channel occupancy, lengths. |
| Pipeline | `pipe_bus.sh` | Runs build → verify → LP → build → verify. |
| Polish | `polish.py` | Sliding-window LNS with the full objective: windowed nets free, others pinned, current solution as hint. |
| Bus regularisation | `regularize.py` (kpy_geo) | Replaces gap sections of neighbouring same-layer nets with `busroute` buses (comb, 0.2 pitch, concentric corners). Kept only if exactly clean, including hole clearance. |
| Metrics | `metrics.py` | Bends per net and gap parallelism (fraction of length next to a neighbour at constant bus pitch). |

## Bus tool and feature library

`busroute.py` routes a group of nets from a JSON spec as parallel lanes. Each lane is an exact offset of a
0/45/90 deg spine with mitred, concentric corners. It handles comb fan-in and fan-out (one 45 deg jog per net,
staggered like a mitred corner) and the neck-down from 0.076 to 0.1 at the bus entry. Auto-spine picks the
fewest bends (straight, or vertical / one 45 deg shift / vertical) that clears all obstacles. Clearance is
checked exactly.

```
kpy_geo.sh busroute.py spec.json --check
kpy_geo.sh busroute.py spec.json --write out.kicad_pcb
```

```json
{"board": "rex.kicad_pcb",
 "buses": [{"name": "demo", "layer": "I1", "nets": ["a","b","c","d","e","f"], "pitch": 0.2, "width": 0.1,
            "fan_width": 0.076,
            "start": [[100.0,110.4],[100.8,110.4],[101.6,110.4],[102.4,110.4],[103.2,110.4],[104.0,110.4]],
            "end":   [[98.0,121.4],[98.8,121.4],[99.6,121.4],[100.4,121.4],[101.2,121.4],[102.0,121.4]]}]}
```

`features.py` holds the parametric generators. Each returns tracks and vias plus a keep-out.
`gallery.py` draws all of them and runs the clearance check (results/features_gallery.png, 0 violations):
- `dogbone` (NE/NW/SE/SW) and `via_in_pad`
- `comb` (fan-in to bus slots) and `neckdown`
- `offset_polyline`, `bus` and `bus_shift` (concentric 45 deg corner set)
- `trombone` and `bump`. Under the vertical/45 deg, monotone-y rules these are trains of 45 deg trapezoid bumps;
  each bump adds 2h(√2−1).
- `pair_meander` (coupled) and `bus_meander` (all lanes stay parallel)
- `pair_breakout_diag`: a P/N pair onto a 45 deg corridor. The trailing ball drops
  s = gap − pitch·√2 so the pair couples at the class pitch, and a skew sawtooth `wiggle` sits on that drop,
  which is the mismatch source.

## Lattice spacing rules (0.1 mm lattice, 0.076/0.1 mm tracks, 0.09 mm clearance)

| Case | Rule |
|---|---|
| Same layer, every node | `|dX| >= 2` (0.2 mm pitch) |
| Same layer, both 45 deg the same way | `|dX| >= 3` at the step start (perpendicular ≥ 0.21 mm) |
| Via (0.35/0.15) vs any track, any layer | `|dX| >= 4, 4, 3, 2` at row offsets 0..3 (hole clearance 0.2) |
| Via vs via | `|dX| >= 5, 5, 5, 4, 3` at row offsets 0..4 (0.45 mm centre-centre) |

## Gotchas
- ortools and pcbnew segfault in one process. Run the solver in `py_sat.sh` and the geometry in `kpy_geo.sh`.
- A pcbnew `Board.Save()` rewrites `rex.kicad_pro`. `verify_board.sh` restores it from git.
- KiCad 10 ignores custom clearance/width rules when net classes set them. That's why DRAM clearance is set in
  the net classes.
