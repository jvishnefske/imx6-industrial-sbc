# DDR3 routing guide (U1 i.MX6 ↔ U2 DDR3 x16)

**State of `rex.kicad_pcb`:** placement final for DDR; via sites cleared; power/GND balls on via-in-pad (VIP); 21 U1 inner-row signal VIPs and the CLK/RESET VIPs placed; pin swaps applied. 34 of 50 DDR nets routed by the SAT pass below (vertical/45 only); route the rest by hand using this plan. DRC: 0 errors, 0 schematic-parity issues.

## SAT routing pass v5 (2026-11-19): 34 of 50 nets routed, vertical/45-degree only
Re-solved with `tools/sat/gen5.py` + `solve5.py` (CP-SAT) under the user's direction rules: every segment is vertical or
45 degrees (no horizontal anywhere, including B.Cu escapes), strictly monotone from U1 to U2 (no backtracking, also inside
the U2 field), <=2 vias per net, one inner layer, B.Cu escapes <=3 mm, lateral excursion <=2 mm, F.Cu unused.
0.076 mm tracks are used inside the BGA fields only (JLC 3-mil BGA fan-out: note on the order). 0 DRC errors, schematic
parity clean, `check5.py` 0 violations. **Not length-tuned yet.** The earlier 37-net route (commit 6234f4c) broke these
rules on 18 nets (12 horizontal segments, 14 backtracks) and was replaced.

- **Routed (34):** lane 0 complete (11/11 incl. DQS0 pair); lane 1 9/11 (missing D12, D14; DQS1 pair routed);
  A/C 14/28 incl. CLK1 pair. Lanes use both inner layers with equal via counts.
- **Left (16):** A0 A2 A3 A4 A5 A7 A10 A14 CS0_B RAS_B WE_B SDBA0 SDODT0 RESET_B, D12 D14.
  The solve is optimal for its option set: every unrouted net is blocked by at least one routed net (A1 alone blocks
  8 west A/C nets at the U2 north field), so trading nets cannot raise the count. Per-net blockers: `tools/sat/diag5.py`.
- **Capacity study (model A: 2 tracks between lands, 3 between vias):** 41/50 (both lanes complete). That solution never
  needs 3 tracks between vias; it uses 2 orthogonally between 0.35/0.15 vias (buildable now with 0.076/0.09) and 2 on
  diagonals. Its extra 7 nets come from its looser virtual clearances (0.076 copper, 0.15 hole, 0.26/0.10 vias, 0.152
  gap pitch), not from 3-track channels.
- Lengths: `tools/sat/lenrep.py` (layer-aware). Tune in the U1-U2 gap (y 112-119.6), not inside the BGA fields.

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