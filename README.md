# mbes-qc-toolkit

Reproducible QC pipeline for raw Kongsberg multibeam echosounder (MBES) data:
decode → georeference → grid → IHO S-44 QC → PDF survey report.

Built and tested on real industry data: raw EM302 `.all` files logged by the survey vessel
**Fugro Brasilis** (cruise FBR20240522, Gulf of Mexico, ~3 km depth), released as CC0 through
NOAA NCEI / IHO DCDB. Fugro's own processed GSF and grid for the same lines are used as an
independent reference.

> Status: early development.

## Pipeline

| Step | Content | Status |
|---|---|---|
| 1. Decode | Own parser for Kongsberg `.all` datagrams (XYZ88, position, attitude, SVP, installation parameters), checksum-verified, counts match MB-System `mbinfo` | **done** |
| 2. Georeference | Soundings from vessel frame to UTM using position, heading and lever arms | planned |
| 3. Grid | Weighted mean/median + uncertainty surface (depth, std, density) → GeoTIFF | planned |
| 4. QC | TPU per sounding, IHO S-44 ed. 6 TVU per order, coverage, density, beam-wise bias, outliers | planned |
| 5. Report | Jinja2 → PDF survey QC report | planned |
| Reference check | Difference against Fugro's processed grid | planned |

IHO S-44 Total Vertical Uncertainty: `TVU_max(d) = sqrt(a² + (b·d)²)`

## QC tests

About 30 tests in seven groups, each with unit tests, a pass/fail criterion and a report figure.
Full catalogue with methods and the commercial tool each one mirrors (SIS QA, HydrOffice QC Tools,
CUBE, Caris, Beamworx AutoPatch): [docs/qc-tests.md](docs/qc-tests.md).

| Group | Examples |
|---|---|
| A. Raw data | datagram integrity, time gaps, installation parameters |
| B. Navigation and motion | position jumps, crab angle, attitude spectra |
| C. Sound velocity | SVP coverage, surface SV, refraction smile/frown |
| D. Soundings | TPU, S-44 TVU/THU per order, flier finder, beam-wise bias |
| E. Grid | CUBE-style surface, density, holidays, coverage |
| F. Independent checks | difference vs. Fugro's grid and GSF, crosslines, patch test |
| G. Report | PDF + `qc_results.json` |

## Quick start

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .[dev]
python scripts/download_data.py --dry-run
python scripts/download_data.py
mbes-qc info data\FBR20240522\multibeam\level_00\FBR20240522_RAW_EM302\0334_20240523_221741_FugroBrasilis.all
pytest
```

See [data/README.md](data/README.md) for source, licence and citation.

## Licence

Code: MIT. Data: CC0 1.0 (Fugro / NOAA NCEI), not for navigation.
