# Fuzz targets (atheris)

| target | entry points | oracle |
|---|---|---|
| `fuzz_sexpr.py` | `tools/periph/sch.py` `parse_top`, `unq`; `tools/periph/schlib.py` `block_span` | malformed text raises `ValueError` only; each top-level span re-parses to its node; `block_span` ends where the span ends |
| `fuzz_footprints.py` | `fab/jlc_align.py` `pads`, `board_footprints` (CPL rotation correction) | never raises; every pad has a number and finite coordinates |
| `fuzz_pathguard.py` | `tools/pathguard.py` `path`, `directory`, `word`, `bounded` | a path is refused or lies inside the checkout / temp dir; a word is refused or cannot be an option or shell syntax; `bounded` stays in range |

Seed corpora are in `corpus/<target>/` (small footprints, a board snippet, a schematic head); `<target>.dict` holds
the grammar tokens.

Run locally (Python 3.12, `pip install --require-hashes --only-binary=:all: -r requirements.txt`):

    cd minimal/fuzz && mkdir -p work/sexpr && python fuzz_sexpr.py work/sexpr corpus/sexpr -dict=sexpr.dict -max_total_time=60

or `just fuzz sexpr 60` from `minimal/`. CI (`.github/workflows/fuzz.yml`) runs every target for 60 s on pull
requests and pushes to `minimal-board`, 600 s daily, and keeps the grown corpus in the Actions cache.

Found so far: `parse_top` ended in `IndexError` on empty or unbalanced text (now `ValueError`), and a pad
coordinate such as `1.2.3` reached `float()` (the pad pattern now takes KiCad decimals only). Both have
regression tests in `tests/test_parsers.py`.
