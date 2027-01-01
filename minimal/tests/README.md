# i.MX 6Quad design-checklist tests (minimal/ board)

One pytest per row of the NXP design checklist in *Hardware Development Guide for i.MX 6QuadPlus, 6Quad,
6DualPlus, 6Dual, 6DualLite, 6Solo* (IMX6DQ6SDLHDG **Rev. 3, 06/2018**, chapter 2, Tables 2-1 to 2-14,
with Tables 2-15, 2-19 and 2-21 where a row points to them). The rows are paraphrased in
`checklist/imx6dq_checklist.yaml`: 60 items. Item 2-14.2 (Table 2-21) runs once per analog module.

## Run

From the repo root:

    nice -n 19 python3 -m pytest minimal/tests -q -rA

You need `pytest` and `pyyaml` for the host python. The suite runs KiCad 10 from nix and only reads the design files:

* `kicad-cli sch export netlist --format kicadxml` on `rex.kicad_sch` gives the netlist model: parts with
  value, footprint, fields and DNP, nets with pin numbers and names, and U1 balls with their i.MX6 pad names.
* `tools/pcb_dump.py` runs with KiCad's python and pcbnew on `rex.kicad_pcb`. It writes the pad positions,
  routed length per net, widths and vias as JSON. The layout checks use it: bulk-cap distance, XTAL trace
  length, bias-resistor distance and the ENET_REF_CLK loop.

Both outputs go into a pytest session tmp dir. How the KiCad tools are found (override with environment
variables):

| what | default | override |
|---|---|---|
| kicad-cli | a `kicad-small-10.*` / `kicad-10.*` wrapper already in `/nix/store`, else `nix build nixpkgs#kicad-small` | `KICAD_CLI` |
| pcbnew python | the python that `_pcbnew.so` links to (found with `ldd`), with the `PYTHONPATH` from the kicad-cli wrapper | `KICAD_PYTHON`, `KICAD_PYTHONPATH` |

## Unit tests of the board tools (no KiCad)

`unit/` tests the scripts in `fab/` and `tools/` themselves: each test runs a real script in-process (so coverage
sees it) on small inputs and checks what it writes. KiCad's `pcbnew` and the `kopt` library are replaced by the
stand-ins in `unit/fakes/` (the pcbnew one records the copper a tool adds or removes), `kicad-cli` by a small script,
and the CP-SAT child processes by `toolharness.FakeSolver`. CI (`.github/workflows/sonar.yml`) runs them with the
KiCad-free checks and sends the coverage to SonarCloud:

    python3 -m pip install --require-hashes --only-binary=:all: -r .github/requirements-tests.txt
    python3 -m pytest minimal/tests/unit minimal/tests/test_pathguard.py minimal/tests/test_parsers.py \
        minimal/tests/test_cpl.py --cov --cov-report=xml:coverage.xml

## Reading results

* **PASSED**: the automated part of the item holds. If an item can only be checked in part, the test
  docstring says what is still left for a human.
* **FAILED**: the design does not meet the item as written. The assertion message names the refs and nets.
  Item 2-12.4 is advisory in the guide ("should consider"), so its failure is a recommendation.
* **SKIPPED**: the reason starts with one of these:
  * `not-applicable:` the feature is unused or the design took the other option. The evidence is shown, for
    example unconnected pads.
  * `needs-judgement:` the check needs datasheet or software data.
  * `needs-measurement:` the check is a bench test.

Some thresholds are not in the guide and are project choices, defined as constants in the test files: XTAL
routed length <= 15 mm, the 2.2 M bias resistor <= 5 mm from the XTALI ball, the DRAM_VREF 0.1 uF <= 5 mm, and
the GPIO_16 to ENET_REF_CLK loop <= 25 mm. Resistor tolerances (1 %, 5 %) are not recorded in the schematic
fields, so no test checks them.

`test_meta.py` checks that every YAML item has exactly one test, named `test_<section>_<table>_<item>_<slug>`
and carrying `@pytest.mark.checklist("<id>")`.

## The guide PDF

The tests do not need the PDF. For a local reference copy, download it to `checklist/IMX6DQ6SDLHDG.pdf`; it is
git-ignored and not redistributed. The nxp.com URL (`/docs/en/user-guide/IMX6DQ6SDLHDG.pdf`) returned 404 on
2026-11-28. The copy used came from
<https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/imx-processors/167183/1/IMX6DQ6SDLHDG.pdf>.
