# DDR3 routing guide (U1 i.MX6 ↔ U2 DDR3 x16)

**State of `rex.kicad_pcb`:** placement final for DDR; via sites cleared; power/GND balls on via-in-pad (VIP); 21 U1 inner-row signal VIPs and the CLK/RESET VIPs placed; pin swaps applied. 41 of 50 DDR nets routed by the SAT pass v7 below (vertical/45 only); route the rest by hand using this plan. DRC: 0 errors, 0 schematic-parity issues.

## SAT routing pass v7 (2026-11-19): 41 of 50 nets routed — third-layer options for address/command
Two variants were solved on top of v6 (`tools/sat/gen7.py`, `solve7.py`, `solve7v.py`, `gapgeo7.py`, `build7.py`,
`check7.py`, `pipe7.sh`); the 40 v6 nets were pinned routed (lexicographic objective).
- **Variant F (F.Cu for A/C/CTL, never data/DQS/CLK; In1 reference rule: no In1 track within 0.3 mm under any F.Cu
  DDR segment):** 40 nets — proven, no net gained. Only A1/A2/A4/A7 have compatible F.Cu ends (a vertical run at
  x≈97 between R10 and C138); SDBA2, WE_B, A0, SDODT0, A3 have no legal F.Cu U2 end (top side over U2 is decaps), and
  RESET_B's F.Cu ends don't meet. With the rule soft: 41 (A6 to F.Cu frees SDBA2) but A6's F.Cu gap leg is not
  realisable around the top-side parts, so 0 buildable gain. **No F.Cu is used on the board.**
- **Variant V (no F.Cu; up to 4 vias for the 10 remaining nets; layer swap I1<->I4 at a mid-gap via):** solver 42
  (43 ruled out). Realised: **A1** (I4 -> via (96.645, 115.8) -> I1) and **A4** (I1 -> via (101.145, 115.8) -> I4),
  each 3 vias incl. its VIP; **CS0_B (routed in v6) could not be re-realised** around the two swap legs in any of
  11 swap-placement variants, so the installed board has 41: lane 0 11/11, lane 1 11/11, A/C 19/28.
- Installed: v7 variant V. DRC 0 errors, 0 parity issues; `check7.py` 0 violations (per-net via budget, vertical/45,
  monotone, channel capacity); KiCad connectivity 41 nets U1->U2.
- **Via-count exceptions (SI):** A1 and A4 have 3 vias (others ≤2) — match their delay against CLK1 with the extra
  via (~0.1 mm-equivalent each); both stay on inner stripline (In1/In4), so no velocity correction is needed.
- **Left (9):** A0 A2 A3 A7 CS0_B RESET_B SDBA2 SDODT0 WE_B. CS0_B is the cheapest to hand-route (it routed in v6;
  its v6 path is now crossed by A4's lower leg on In4).

## SAT routing pass v6 (2026-11-19): 40 of 50 nets routed, vertical/45-degree only
`tools/sat/gen6.py` + `solve5.py` (CP-SAT), real JLC rules, same direction rules as v5: every segment vertical or 45 deg,
strictly monotone U1 -> U2, <=2 vias per net, one inner layer, F.Cu unused, lateral excursion <=2 mm. New in v6:
- B.Cu escapes thread between the edge-row lands in two fixed slots per channel (+-0.09 mm at 0.09 width between plain
  lands, +-0.083 mm at 0.076 width next to a VIP), to slotted via rows outside the BGA edges.
- B.Cu escape limit: total <=3 mm OR <=1.5 mm outside the ball field.
- Inner-layer lines at +-0.083 mm so two 0.076 tracks fit between 0.35/0.15 VIPs.
0 DRC errors, schematic parity clean, `check5.py` 0 violations incl. the channel-capacity assertion; KiCad connectivity
confirms all 40 nets U1->U2. 0.076 mm tracks inside BGA fields only (JLC 3-mil fan-out: note on the order).
**Not length-tuned yet.** Solver bound proves no 41-net solution exists in this option set.

- **Routed (40):** lane 0 11/11, lane 1 11/11 (both complete, DQS0/DQS1 pairs), A/C 18/28 incl. CLK1 pair.
- **Left (10):** A0 A1 A2 A3 A4 A7 SDBA2 SDODT0 WE_B RESET_B (west A/C to U2 south rows, plus RESET).
  Blockers (`tools/sat/diag5.py`): A1/A4 by A6/A8/A11 (+A14 order); A2 by A5/A8/A11/A14; A7 by A8/A14;
  A0 by A10/A13/CAS_B; A3 by CAS_B/CS0_B/RAS_B/SDBA0; WE_B by CS0_B/SDBA0; SDODT0 by CAS_B/SDBA0/SDBA1;
  SDBA2 by A15; RESET_B crosses A9/A12/A15/SDCKE0.
- Two-track channels are available (2,348 conflict-free opposite-slot pairs in 13 U1 channels) but the optimum uses
  only one (In1, U1 vias (97.6,107.2)-(98.4,107.2): A10 + SDBA1); B.Cu channels carry <=1.
- Lengths: `tools/sat/lenrep.py`. Tune in the U1-U2 gap (y 112-119.6), not inside the BGA fields.

## Rules that already hold
- Through-hole vias only (`rex.kicad_dru`). VIPs are 0.35/0.15 mm, filled and capped (order note: POFV).
- DRAM net classes: 0.1 mm track, **0.09 mm clearance** (needed for 2 tracks between U1 balls). DRC enforces only 0.09 everywhere — keep ≥0.1 mm (≥0.2 mm on long parallel runs) yourself outside the BGAs. KiCad 10 ignores custom clearance/width rules when net classes set them.
- Inside BGA fields you may use 0.076 mm (3 mil) escape tracks where two must pass between a VIP ball and a land (JLC "BGA fan-out only" capability — note it on the order).
- Channel capacity (0.8 mm pitch): B.Cu between 0.35 mm lands = 2 tracks; between through vias = 1 track (hole clearance binds); inner-layer diagonals open only where vias are staggered/missing.

## Layer plan
| Group | Long run | Ends | Reference |
|---|---|---|---|
| Lane 0, Lane 1 | **In1** | B.Cu stubs ≤3 mm, or VIP | In2 GND |
| A/C (17 nets) | **In4** | B.Cu stubs ≤3 mm, or VIP | In3 PWR |
| A/C (10 nets incl. CLK pair) | **In1, west of x≈103 mm** (data stays east) | same | In2 GND |
| RESET_B | In4 (async, unmatched) | VIP at both ends | — |
- **F.Cu: no DDR signals.** B.Cu: escapes only (≤3 mm), also used to fix local order (a B.Cu stub crosses In1/In4 traffic freely).
- In1 and In4 are both stripline → same propagation delay, so A/C on In4 vs CLK on In1 can be matched on length.
- Every net: one via (or VIP) near U1 + one near U2 → equal via counts per lane.

## Escape plan
- **U1 rows AC/AD/AE** (outer 3 rows, toward U2): escape on **B.Cu**, 2 tracks per ball channel, to a via row just south of U1 (y≈110.6–111.4 mm), then down to the assigned layer. Rows AE..AC have no signal VIPs, so inner layers under them are open.
- **U1 rows W/Y/AA/AB**: **VIP already placed** → leave on the assigned inner layer straight south between the AB-row VIPs (1 track per channel per layer; In1+In4 give 2; open space east of x=101 and west of x=97.6 for overflow).
- **U2 north group** (y 122.2/123.0/123.8, cols 9/8/7): vias in a row north of U2 (y≈121.4, between the MECH balls) → B.Cu into the balls (2 per channel), or VIP at the ball.
- **U2 south group** (y 127.0/127.8, cols 3/2): vias in the **centre gap** (two rows at y≈124.6 and 126.2, 0.8 mm pitch, ≥0.44 mm from ball rows) → B.Cu stubs down into the balls. The gap is clear of parts except R3 (CLK terminator at 102.2, 124.1).
- **U2 row 128.6 (col 1: SDODT0)**: via south of U2 (y≈129.6) → B.Cu up.
- Lane order conflicts that swaps can't remove (D0 bit-0, DQM0, DQS0 in lane 0) — resolve with the B.Cu stub at the U2 end, not with extra vias.

## Pin swaps applied (sheet [04], verified on netlist)
- Lane 0: D4 ↔ D5 (U2 A2/A3). Lane 1: D9 ↔ D12 (U2 F7/F2). Chosen to cut length spread with no added crossings. Bit 0 fixed (D0→D7, D8→E3); DQM/DQS stay with their lane; no A/C pins changed.

## Length targets
| Group | Reference | Tolerance |
|---|---|---|
| Lane 0: D0–D7, DQM0 | DQS0_P | ±25 mil (±0.635 mm) |
| Lane 1: D8–D15, DQM1 | DQS1_P | ±25 mil |
| A/C/CTL (all except RESET) | CLK1_P | ±100 mil (±2.54 mm) |
| DQS0, DQS1, CLK1 P↔N | — | ≤5 mil (0.127 mm) |
Route the longest net of each group first; tune the rest up to it in the open area between U1 and U2 (≈11 mm gap), never inside the BGA fields.

## KiCad 10 tuning settings
- Route → *Tune Length* (single track), *Tune Diff Pair* (pairs), *Tune Skew* (P/N).
- Target: from the report below (reference net length). Tolerance as table.
- Meander: style rounded or 45°, min amplitude 0.3 mm, max amplitude 1.0 mm, spacing 0.3 mm (≥3× track width), single-sided, keep meander clear of other nets by 0.2 mm.
- Diff pairs (DQS/CLK): 0.1 mm / 0.15 mm gap (net class); tune coupled; fix P/N skew last with *Tune Skew*.

## Checking lengths
```
<kicad python> minimal/tools/ddr_lenrpt.py minimal/rex.kicad_pcb
```
Prints routed U1→U2 length per net (track + via barrels), skew vs reference and PASS/FAIL per group. `<kicad python>` = the KiCad 10 Python with `pcbnew` (see project notes: nix `kicad` package).

## Known open items (not DDR signals)
- VREFCA island: C4 + U2 M8 not yet tied to the VREF tree (R11/R12 → C3/U2 H1/U1 AC2).
- ZQ: R4 ↔ U2 L8 unrouted.
- 4 power balls still on dog-bones (top side occupied).

## Per-net plan

**Address / command / clock**

| Net | U1 ball | U1 escape | U2 ball | U2 side | U2 entry | Long run |
|---|---|---|---|---|---|---|
| A13 | AC17 | B.Cu → via S of U1 | T3 | south | B.Cu ← via in centre gap | In4 |
| WE_B | AB16 | VIP (placed) | L3 | south | B.Cu ← via in centre gap | In1 (west, x<103) |
| SDODT0 | AC16 | B.Cu → via S of U1 | K1 | south | B.Cu ← via S of U2 | In1 (west, x<103) |
| CAS_B | AE16 | B.Cu → via S of U1 | K3 | south | B.Cu ← via in centre gap | In1 (west, x<103) |
| CS0_B | Y16 | VIP (placed) | L2 | south | B.Cu ← via in centre gap | In1 (west, x<103) |
| A10 | AA15 | VIP (placed) | L7 | north | B.Cu ← via N of U2 | In1 (west, x<103) |
| RAS_B | AB15 | VIP (placed) | J3 | south | B.Cu ← via in centre gap | In1 (west, x<103) |
| SDBA0 | AC15 | B.Cu → via S of U1 | M2 | south | B.Cu ← via in centre gap | In1 (west, x<103) |
| SDBA1 | Y15 | VIP (placed) | N8 | north | B.Cu ← via N of U2 | In1 (west, x<103) |
| A2 | AA14 | VIP (placed) | P3 | south | B.Cu ← via in centre gap | In4 |
| A1 | AB14 | VIP (placed) | P7 | north | B.Cu ← via N of U2 | In4 |
| A0 | AC14 | B.Cu → via S of U1 | N3 | south | B.Cu ← via in centre gap | In4 |
| CLK1_P | AD14 | B.Cu → via S of U1 | J7 | north | VIP (placed, R3/R7 stub) | In1 (west, x<103) |
| CLK1_N | AE14 | B.Cu → via S of U1 | K7 | north | VIP (placed, R3/R7 stub) | In1 (west, x<103) |
| A4 | W14 | VIP (placed) | P8 | north | B.Cu ← via N of U2 | In4 |
| A3 | Y14 | VIP (placed) | N2 | south | B.Cu ← via in centre gap | In4 |
| A8 | AB13 | VIP (placed) | T8 | north | B.Cu ← via N of U2 | In4 |
| A6 | AC13 | B.Cu → via S of U1 | R8 | north | B.Cu ← via N of U2 | In4 |
| A5 | AE13 | B.Cu → via S of U1 | P2 | south | B.Cu ← via in centre gap | In4 |
| A7 | Y13 | VIP (placed) | R2 | south | B.Cu ← via in centre gap | In4 |
| A14 | AA12 | VIP (placed) | T7 | north | B.Cu ← via N of U2 | In4 |
| SDBA2 | AB12 | VIP (placed) | M3 | south | B.Cu ← via in centre gap | In4 |
| A11 | AC12 | B.Cu → via S of U1 | R7 | north | B.Cu ← via N of U2 | In4 |
| A12 | AD12 | B.Cu → via S of U1 | N7 | north | B.Cu ← via N of U2 | In4 |
| A9 | AE12 | B.Cu → via S of U1 | R3 | south | B.Cu ← via in centre gap | In4 |
| A15 | Y12 | VIP (placed) | M7 | north | B.Cu ← via N of U2 | In4 |
| SDCKE0 | Y11 | VIP (placed) | K9 | north | B.Cu ← via N of U2 | In4 |

**Lane 0 (CPU D0-7 -> U2 upper byte)**

| Net | U1 ball | U1 escape | U2 ball | U2 side | U2 entry | Long run |
|---|---|---|---|---|---|---|
| D3 | AA5 | VIP (placed) | C8 | north | B.Cu ← via N of U2 | In1 |
| D6 | AB4 | VIP (placed) | B8 | north | B.Cu ← via N of U2 | In1 |
| D2 | AC4 | B.Cu → via S of U1 | C3 | south | B.Cu ← via in centre gap | In1 |
| D7 | AE4 | B.Cu → via S of U1 | C2 | south | B.Cu ← via in centre gap | In1 |
| DQM0 | AC3 | B.Cu → via S of U1 | D3 | south | B.Cu ← via in centre gap | In1 |
| DQS0_N | AD3 | B.Cu → via S of U1 | B7 | north | B.Cu ← via N of U2 | In1 |
| DQS0_P | AE3 | B.Cu → via S of U1 | C7 | north | B.Cu ← via N of U2 | In1 |
| D0 | AD2 | B.Cu → via S of U1 | D7 | north | B.Cu ← via N of U2 | In1 |
| D1 | AE2 | B.Cu → via S of U1 | A7 | north | B.Cu ← via N of U2 | In1 |
| D4 | AC1 | B.Cu → via S of U1 | A3 | south | B.Cu ← via in centre gap | In1 |
| D5 | AD1 | B.Cu → via S of U1 | A2 | south | B.Cu ← via in centre gap | In1 |

**Lane 1 (CPU D8-15 -> U2 lower byte)**

| Net | U1 ball | U1 escape | U2 ball | U2 side | U2 entry | Long run |
|---|---|---|---|---|---|---|
| D15 | AC7 | B.Cu → via S of U1 | H7 | north | B.Cu ← via N of U2 | In1 |
| D11 | AE7 | B.Cu → via S of U1 | H3 | south | B.Cu ← via in centre gap | In1 |
| D10 | AA6 | VIP (placed) | H8 | north | B.Cu ← via N of U2 | In1 |
| D14 | AB6 | VIP (placed) | G2 | south | B.Cu ← via in centre gap | In1 |
| DQM1 | AC6 | B.Cu → via S of U1 | E7 | north | B.Cu ← via N of U2 | In1 |
| DQS1_P | AD6 | B.Cu → via S of U1 | F3 | south | B.Cu ← via in centre gap | In1 |
| DQS1_N | AE6 | B.Cu → via S of U1 | G3 | south | B.Cu ← via in centre gap | In1 |
| D12 | AB5 | VIP (placed) | F7 | north | B.Cu ← via N of U2 | In1 |
| D13 | AC5 | B.Cu → via S of U1 | F8 | north | B.Cu ← via N of U2 | In1 |
| D8 | AD5 | B.Cu → via S of U1 | E3 | south | B.Cu ← via in centre gap | In1 |
| D9 | AE5 | B.Cu → via S of U1 | F2 | south | B.Cu ← via in centre gap | In1 |

**Reset (async)**

| Net | U1 ball | U1 escape | U2 ball | U2 side | U2 entry | Long run |
|---|---|---|---|---|---|---|
| RESET_B | Y6 | VIP (placed) | T2 | south | VIP (placed, R3/R7 stub) | In4 (async) |
## Hybrid bus router pass (tools/bus, 2026-11-20)

**Board state:** the committed 41-net v7 DDR route is kept. The exact-lattice result didn't beat it (40 nets, see
below). Board changes in this pass:
- Removed the 7 dangling placeholder VIPs of unrouted nets: RESET_B (U1 side), A2, A3, A7, CS0_B, SDBA2, WE_B.
  The RESET_B terminator VIP at U2 T2 is kept.
- Routed ZQ: R4 pad 2 → U2 L8 VIP on F.Cu, 0.1 mm, vertical/45°, jogging east around the A10 via.
- DRC with parity: 0 errors.

**Exact model results.** Lattice tables are exact against fixed copper, net-to-net rules are exact on the lattice,
and every result was built and DRC-checked.

| Run | Result |
|---|---|
| Incremental, west→east south-row order | 40/50 nets, all ≤2 vias after polish, DRC 0 errors, check8 clean |
| Same with LP geometry (step classes kept) | lane max 20.49 / 21.51 mm, A/C max 24.52 mm; lateral 140 → 139 mm; bends 302 → 300 |
| Bus regularisation of the gap (busroute) | parallelism 14% → 67%, but bends/net 8.0 → 10.5 and group max +0.25 mm, so not used |
| Joint solve, 50 nets, ≤2 vias, lanes pinned (E1) | INFEASIBLE (proved, 1233 s) |
| Joint solve, 49 nets without RESET (E1b) | INFEASIBLE (proved, 1068 s) |
| Joint solve, blocked nets allowed 3 vias + mid-gap swap row (E2) | UNKNOWN after 1500 s |
| Most-constrained-first order (E6) | the 9 previously blocked nets all fit; then A9, A7, A5, SDBA2 and CLK1 blocked (stopped at 32) |

**What E1/E1b prove:** with the data-lane routing pinned as polished, there is no assignment under these rules
that routes all address/command nets:
- vertical/45° only and monotone
- ≤2 vias per net
- B.Cu escape ≤3 mm, or ≤1.5 mm outside the field
- lateral excursion ≤2 mm
- 0.2 mm lattice pitch and the exact via keep-outs

The binding corridor is U2's west north field (x 97–102.6 mm, y 121.2–123.8). It's the only way to the south-row
balls (rows 1–3). Its inner-layer channels between the power VIPs hold one track each. That's fewer channels than
the 14 south-row A/C nets plus RESET need, once the north-row nets' entries and the CLK pair are placed. Greedy order
decides which nets lose. Routing all 50 needs either a 3rd via for some west A/C nets (a mid-gap layer swap), or
freeing channels in the U2 west north field (e.g. sharing VSS/VDD VIPs).

## "Go for 50" concession pass (48/50 routed)

Board: 48 of 50 DDR nets routed U1->U2, DRC 0 errors. Unrouted: **A7, SDBA2**.
RAS_B no longer runs between CLK1_P/N: the CLK1 pair was re-routed coupled, and the CLK1_N terminator
stub now has no other-net In1 track within 0.3 mm. Other copper is unchanged from the 41-net route.

Concession used per net (hard rules kept: through vias, vertical/45 deg, monotone, no swaps, pairs coupled):

| Net | Vias | Concession |
|---|---|---|
| SDODT0 | 0 | all-B.Cu route (11.4 mm B.Cu through the gap; escape/lateral relaxed) |
| SDCKE0 | 0 | all-B.Cu route (10 mm B.Cu through the gap) |
| RESET_B | 3 | 3 vias (In1->In4 swap) |
| A0 | 2 | relaxed escape (6.1 mm B.Cu from U1), lateral 2.4 mm |
| A2 | 2 | relaxed escape (6.6 mm B.Cu into U2), lateral 3.6 mm |
| A3 | 2 | relaxed escape (5.4 / 7.4 mm), lateral 4.8 mm |
| RAS_B | 2 | relaxed escape (3.2 / 5.7 mm) |
| SDBA0 | 2 | relaxed escape at U2 (3.7 mm) |
| CS0_B | 2 | lateral 2.1 mm |
| A1, A4 | 3 | 3 vias (from the v7 route) |
| others | <=2 | none |

**Why A7 and SDBA2 are still open:** A7's minimal blocking set is 12 nets (A11, A13, A14, A2, A6, A8, A9, RESET_B,
SDBA0, SDBA1, SDCKE0, WE_B). Freeing A7 with them, or with V1 via sharing, is infeasible against the rest of the
fixed copper. Freeing all 28 A/C nets with every concession (data lanes fixed) gave UNKNOWN after 25 min, so 50 is
neither found nor proven impossible. The next levers are F.Cu hops for A/C (concession 5, not yet in the solver),
or freeing a data lane.

**Field via sharing (U2 west-north field):** V1 (T9/N9 straps), V2 (K8/J8 straps), V3 (both) and V4 (+ VREF/ZQ
relocation) were all DRC clean, but each gained at most 1 net in the strict 2-via incremental solve
(baseline 39, V1 40, V2 40, V3 38, V4 38). None is installed.

**Open SI items:** the B.Cu gap runs (SDODT0, SDCKE0, and the long escapes of A0/A2/A3) are referenced to the In4
fill, so keep In4 traffic out from under them when tuning. Nothing is length-tuned (longest 28.0 mm).

Tools: `bus/lattice.py` (`FREE_NETS`, `BAND_LAYERS`, `REF_KEEP`), `bus/solve_lat.py` (`--gapB`, `--relax-escape`,
`--maxvia`), `bus/addnets.py` (greedy concession router), `bus/blockset.py` (minimal blocking set),
`bus/fieldmod.py` (power-via sharing), `sat/check8.py` (`CONCESS` env).

## 50/50 routed (A7, SDBA2 added; 2026-11-20)

All 50 DDR nets are routed U1→U2. DRC with schematic parity: 0 errors. check8: 0 violations, with the concession
list below (`CONCESS=...`). Channel capacity: 0 violations. No F.Cu signal routing.

**How:**
- **Blockers:** A7 and SDBA2 were blocked only by address/command copper. Each routes alone in about 2 s once
  all 26 A/C nets are free; the data lanes are not involved.
- **Search:**
  - A joint re-solve of all 26 A/C nets was UNKNOWN after 1500 s.
  - These subsets were all proven INFEASIBLE: A7 with its 12-net blocking set; the 14-net set (blocking set + A7 +
    SDBA2); and that 14-net set plus each 4-net neighbour group.
  - **Feasible (1167 s):** the 14-net set + {A10, A12, A15, A0} + {A1, A3, A4, A5}, with the data lanes, CLK1,
    CAS/RAS/CS0/ODT0 fixed.
- **F.Cu:** added to the lattice (`FCU=1`) and solver (`--gapF`) as a concession. It requires a 0.3 mm In1
  centreline keep-out and F-side courtyards. It routed nothing extra, because In1 is dense across the gap. The
  F.Cu A1 leg from the joint solve broke the In1 reference rule; A1 was re-solved without F.Cu (4 vias, proven
  minimal: 2 and 3 are infeasible).

**Vias per net:**

| Vias | Count | Nets |
|---|---|---|
| 0 | 2 | SDCKE0, SDODT0 (B.Cu only) |
| 2 | 46 | All other nets, including RESET_B |
| 3 | 1 | A1 (4 when re-solved alone; 3 in the joint polish) |

A4 and RESET_B dropped from 3 vias to 2.

**Polish:** a full-objective re-solve of the 22 changed nets (1200 s, within 1.7% of the bound) gave:

| Metric | Before | After |
|---|---|---|
| Bends | 987 (44.9 per net) | 377 (17.1 per net) |
| Lateral travel | 261 mm | 182 mm |
| Vias | 44 | 43 |
| Longest A/C net | 29.23 mm | 28.04 mm |

**Concessions** (nets in the re-solved set may use: B.Cu in the gap, ≤4 vias, relaxed escape, 5 mm lateral window):
`A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 A10 A11 A12 A13 A14 A15 SDBA0 SDBA1 SDBA2 SDCKE0 WE_B RESET_B`, plus the earlier
`CS0_B` (lateral 2.1 mm), `RAS_B` (escape) and `SDODT0` (B.Cu, 0 vias). check8 flags exactly these when run without
`CONCESS`.

**Lengths** (untuned; all tuning is still to do):

| Group | Pass | Longest |
|---|---|---|
| Lane 0 | 2/11 | 23.36 mm |
| Lane 1 | 1/11 | 24.24 mm |
| A/C vs CLK1 | 11/27 | 28.04 mm |

| Pair | P/N skew |
|---|---|
| DQS0 | 26 mil |
| DQS1 | 62 mil |
| CLK1 | 25 mil |

**SI notes:**
- SDCKE0 and SDODT0 run on B.Cu through the gap, referenced to In4 fill: keep In4 traffic out from under them.
- A1's 4 vias and the 0-via B.Cu nets have different delay from the 2-via stripline nets; match on delay when
  tuning.

## SI cleanup and length tuning (rule-compliant meanders)

**SI cleanup:**
- **In3 +3V3 plane:** it had no via into it, so KiCad kept every fragment, including 18 slivers of 0.154 mm²
  between DDR vias. A filled via-in-pad in L1 pad 1 (+3V3, outside the +1V5_DDR region) connects the plane, and
  the default island removal drops the slivers. isolated_copper went from 19 to 0.
- **SDCKE0/SDODT0 on B.Cu:** they can't leave B.Cu. With the other 48 nets fixed, inner-only (even with ≤4 vias)
  and B.Cu with any In4 keep-out (`REF_KEEP_B` = 0.2 or 0.3 mm) are both proven infeasible: the run has to cross
  the In4 bundles. Four GND stitching vias were added next to the runs.
- **B.Cu-over-In4 report:** check8 now prints B.Cu length (in the gap) with another net's In4 track within 0.3 mm,
  per net: SDCKE0 11.2 mm, SDODT0 11.1, A5 9.9, WE_B 9.8, A10 8.9, SDBA1 8.3, A13 4.7, others < 1.
  `REFB_STRICT=<mm>` turns a per-net total above that into a violation.
- **In4 lens splits:** these are two nets passing on opposite sides of a gap GND via. Straightening them changes
  topology (move the via or re-solve), so they're left as is.

**Tuning:** `tools/bus/tune.py` replaces vertical In1/In4 runs in the gap (y 109.8–121.2) with 45° sawtooth trains.
- **Shape:** amplitude 0.25 mm, ≥0.2 mm to other nets, exact clearance check, with a shrink/shift fallback.
- **Gain:** a sawtooth adds (√2−1) = 0.414 mm per mm of vertical run used, so **a vertical/45°, monotone route can
  never exceed √2 × its vertical span**. With unlimited room, that caps the passes at LANE0 8/11, LANE1 10/11 and
  A/C 24/27, because the strobes and clock are shorter than the longest nets can be matched to.
- **Targets:** per group, T = max(P, N) of the strobe/clock pair (delay-equivalent: B/F copper × 0.84), so only the
  shorter pair member grows. P/N is matched on physical length.

| Group | Before | After | Worst skew |
|---|---|---|---|
| Lane 0 (±25 mil) | 2/11 | 4/11 | +279 mil (+49 ps): D2–D7 and DQM0 are 94–254 mil too long |
| Lane 1 (±25 mil) | 1/11 | 5/11 | +168 mil (+30 ps): D14 +143, D9 +54 |
| A/C (±100 mil vs CLK1) | 11/27 | 11/27 | +329 mil (+58 ps): 16 nets are longer than CLK1 can reach |
| DQS0 P/N | 26.1 mil | **0.0** | |
| DQS1 P/N | 61.5 mil | **0.0** | |
| CLK1 P/N | 25.0 mil | 25.0 (4.4 ps) | CLK1_N is boxed in by RAS_B and CLK1_P on In1; no room even at 0.12 mm spacing |

ps figures use 6.92 ps/mm (inner-layer stripline). Still too short after tuning (mm): D13 1.80, SDCKE0 1.72,
A6 1.63, A10 1.58, D15 1.28, A8 1.24, A11 1.07, SDODT0 0.86, A13 0.67, CLK1_N 0.63.

**To meet spec, one of these is needed:**
1. Allow horizontal legs inside meander boxes only. These are still monotone (no backtracking) and add about 1.7 mm
   per mm of run, which removes the √2 cap.
2. Re-route the long outliers shorter (LANE0 D2–D7 and DQM0; A/C CS0_B, A3, WE_B, SDBA0) with a min-max-length
   objective.
3. Lengthen DQS0, CLK1 and DQS1 outside the gap.

## Decision: current skew accepted (2026-11-20)
Length tuning stops at the state of commit 907335e. The vertical/45°-only, no-backtracking rule caps how much a net can grow (√2 × vertical run), and the owner chose to accept the remaining skew rather than relax the rule or re-route outliers.

| Group | Pass | Worst skew |
|---|---|---|
| Lane 0 (±25 mil vs DQS0) | 4/11 | +279 mil / ~49 ps |
| Lane 1 (±25 mil vs DQS1) | 5/11 | +168 mil / ~30 ps |
| A/C (±100 mil vs CLK1) | 11/27 | +329 mil / ~58 ps |
| DQS0 / DQS1 / CLK1 P/N | — | 0 / 0 / 25 mil (4.4 ps) |

Bring-up requirements that follow from this:
- Run the i.MX6 MMDC write leveling, read DQS gating and read/write delay calibration (NXP DDR stress test tool), and put the resulting values in the U-Boot DCD.
- Start at DDR3-800 (400 MHz). Raise the clock only after the stress test passes with margin.
- U2 is H5TC4G63AFR (512 MB, 15 row bits) at 1.5 V; see the MMDC row/size settings.

If timing margin proves insufficient, the documented next steps are: horizontal-leg serpentines inside reserved tuning boxes, or a length-aware re-route of the long outliers (D2–D7, DQM0, D14, CS0_B, A3, WE_B).
