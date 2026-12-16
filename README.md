# mbes-qc-toolkit

**Raw multibeam data in, survey QC report out.** A Python pipeline that reads raw Kongsberg `.all`
files byte by byte, georeferences and grids the soundings, and runs the quality checks a hydrographic
surveyor does before data is delivered, measured against IHO S-44.

![Swath ribbon, lines 0334–0336](docs/img/overview.png)

*Nine hours of transit data from the survey vessel **Fugro Brasilis** (Kongsberg EM302, Gulf of
Mexico, 2 800–3 200 m depth). 4.8 million soundings along about 140 km of track, gridded at 50 m and shown
as a hillshade along the track. The dark specks are fliers, see [Findings](#findings).*

**Status:** decoding, georeferencing, gridding and 14 QC tests run end to end on real data
(29 unit/integration tests). Next: PDF report and comparison with Fugro's processed data.

---

## Why this project

The most valuable step in a multibeam survey is not acquisition but the QC that happens after it.
Before a dataset goes to the client, someone has to answer: Is the raw data complete? Is the
sound speed right? Do the outer beams agree with nadir? Is the sounding density high enough, and does
the uncertainty meet the specified IHO order?

Commercial packages (Kongsberg SIS QA, Caris HIPS, QPS Qimera, HydrOffice QC Tools) answer this
behind a GUI. I wanted to understand every step, so I built the chain myself on real industry data:

- **No black boxes in decoding.** The `.all` reader is written from the Kongsberg datagram
  specification with checksum verification, and its counts are checked against MB-System.
- **Real data, real problems.** The data is raw EM302 logging from a Fugro vessel, released as CC0
  through NOAA NCEI. It has the issues real data has (see Findings).
- **Independent reference.** Fugro's own processed GSF and grid for the same lines are in the same
  archive, so my processing can be compared with a professional result.
- **Tested.** Every decoder and QC test has unit tests on synthetic data, plus integration tests on
  the real files.

## Findings

`mbes-qc run` on lines 0333–0336 against IHO S-44 **Order 2** (the order for depths beyond 100 m),
50 m grid:

```
ID   Test                                     Status  Summary
A1   Datagram integrity                       PASS    415137 datagrams in 4 files, 0 files with errors
A2   Ping time continuity                     WARN    nominal ping cycle 5.34 s, 1 gaps, 0 non-increasing timestamps
A3   Sensor update rates                      PASS    attitude 100 Hz, position 1.00 Hz (lowest over all files)
A4   Installation parameters consistent       PASS    83 parameters compared across 4 files, 0 differ
A5   Valid beam ratio                         PASS    4875439 of 5118336 beams valid (95.25 %)
C1   SVP age and coverage                     FAIL    profile from 2020-12-17 00:01:04 UTC is 1254 days old at survey start
C2   Surface sound speed vs. profile          FAIL    median delta +2.91 m/s, max |delta| 4.44 m/s, 41.5 % of pings within 2 m/s
C3   Swath curvature (refraction)             PASS    worst bias -0.59 m at +0 deg (0.021 % of depth)
D2   Soundings within TVU (Order 2)           PASS    99.961 % within TVU; 95th percentile uses 5.6 % of the allowed TVU
D4   Flier finder                             WARN    10867 fliers (0.223 %), 9283 too deep / 1584 too shallow, worst +503.9 m
D5   Beam-wise noise                          PASS    median beam spread 1.15 m, 0 noisy beams
E2   Sounding density                         PASS    98.60 % of 166621 nodes have >= 5 soundings, median 31 per 50 m node
E3   Holidays (coverage gaps)                 WARN    34 enclosed empty groups, 2 of >= 3 nodes
E5   Node uncertainty vs. TVU (Order 2)       PASS    100.00 % of nodes pass; median node uses 4.5 % of TVU
```

Full results with details per test are written to `output/qc_results.json`. What I would write in the
QC note:

**1. Stale sound velocity profile (C1 FAIL, C2 FAIL), but no measurable refraction error (C3 PASS).**
All four files use the same SVP, dated 2020-12-17. The lines were logged in May 2024, 1 254 days
later. SIS has extended the profile from the deepest measured point to 12 000 m in one 7 000 m step.
The transducer sound speed probe reads on median 2.9 m/s (max 4.4 m/s) faster than the profile at
transducer depth, so the water column has changed since the cast. On a shelf survey this would
cause a clear smile/frown and fail. Here the stacked swath curvature stays within ±0.6 m (0.02 % of
depth), because at 3 km depth the EM302 swath only reaches about ±27°, where ray bending from a wrong
profile is small. *Action:* the data is usable for Order 2, but the profile should be replaced with
a contemporary cast or a model profile (e.g. World Ocean Atlas) before any higher-order use.

**2. Nadir artefact.**
Within ±2° of nadir the soundings sit on median 0.6 m deeper than the neighbouring beams (C3
curve). This pattern is typical of the bottom-detection change from amplitude to phase detection
near nadir. It is well below the Order 2 limit.

**3. Fliers left after real-time cleaning (D4 WARN).**
10 867 soundings (0.22 %) lie beyond max(5 σ_node, ¼ TVU) from their node median, worst 504 m too
deep. 85 % are too deep. They form two bands at ±0.5–1 km across track, plus a dense cluster of deep
fliers near nadir between 70 and 100 km along track (see the QC panel). The bands are consistent
with transmit-sector boundaries, but that still has to be verified. *Action:* flag the fliers before
gridding (the pipeline already grids without them), then compare with what Fugro rejected in its
processed GSF (test F2).

**4. Data gap between lines 0333 and 0334 (A2 WARN).**
Logging stopped for 300 s at 22:12:36 UTC. There is no data loss inside any line.

**5. Coverage and density.**
The swath is 2.95 km wide, 1.0 × water depth, so full-coverage line spacing at this depth must stay
below about 2.5 km. 98.6 % of 50 m nodes have ≥ 5 soundings (E2). Two small enclosed holidays of
9 and 3 nodes (E3). They are acceptable for Order 2 (5 % coverage required), but would fail for
Order 1a.

**6. Precision is far inside Order 2.**
99.96 % of soundings lie within TVU of their node median (D2), and the median node uses 4.5 % of
the TVU budget (E5). At 3 000 m the Order 2 limit is √(1.0² + (0.023 · 3000)²) ≈ 69 m. This is
internal consistency only; absolute accuracy is checked against Fugro's grid in test F1.

![QC panel](docs/img/qc_panel.png)

*Top: fliers along the track, coloured by residual (across-track exaggerated). Bottom: fliers by beam
angle, stacked swath curvature relative to nadir, and soundings per 50 m node.*

## Pipeline

| Step | Content | Status |
|---|---|---|
| 1. Decode | Own parser for Kongsberg `.all` datagrams (XYZ88, position, attitude, SVP, installation parameters), checksum-verified, counts match MB-System `mbinfo` | **done** |
| 2. Georeference | Position interpolated to ping time, UTM projection, rotation by heading, transducer depth | **done** |
| 3. Grid | Binned mean, std and density per node | **done** (CUBE-style uncertainty surface planned) |
| 4. QC | 14 of ~30 tests: integrity, timing, sensors, SVP, swath curvature, S-44 TVU, flier finder, beam noise, density, holidays, node uncertainty → `qc_results.json` | **in progress** |
| 5. Report | PDF survey QC report (reportlab) + `qc_results.json`, `mbes-qc run --report`. Example: [reports/qc_report_FBR20240522.pdf](reports/qc_report_FBR20240522.pdf) | **done** |
| Reference check | Difference against Fugro's processed grid and GSF | planned |

Known limitations: no tide or dynamic draft correction (negligible at 3 km depth versus the S-44
TVU, not negligible on a shelf survey).

## QC tests

About 30 tests in seven groups, each with unit tests, a pass/fail criterion and a report figure.
Full catalogue with methods and the commercial tool each one mirrors (SIS QA, HydrOffice QC Tools,
CUBE, Caris, Beamworx AutoPatch): [docs/qc-tests.md](docs/qc-tests.md).

| Group | Examples |
|---|---|
| A. Raw data | datagram integrity, time gaps, installation parameters |
| B. Navigation and motion | position jumps, crab angle, attitude spectra |
| C. Sound velocity | SVP age and coverage, surface SV, refraction smile/frown |
| D. Soundings | TPU, S-44 TVU/THU per order, flier finder, beam-wise bias |
| E. Grid | CUBE-style surface, density, holidays, coverage |
| F. Independent checks | difference vs. Fugro's grid and GSF, crosslines, patch test |
| G. Report | PDF + `qc_results.json` |

## Quick start

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .[dev]
python scripts/download_data.py              # lines 0334-0336, ~655 MB
mbes-qc info data\FBR20240522\multibeam\level_00\FBR20240522_RAW_EM302\0334_20240523_221741_FugroBrasilis.all
mbes-qc run data\FBR20240522\multibeam\level_00\FBR20240522_RAW_EM302 --order 2 --cell 50
python scripts/make_figures.py               # regenerates the figures above
pytest
```

Example output of `mbes-qc info`:

```
0334_20240523_221741_FugroBrasilis.all  (EM302, 138.6 MB)
  Integrity   OK: 137238 datagrams, bad STX 0, bad ETX 0, bad checksum 0, truncated tail 0 B
  Pings       3918 over 3.00 h (2024-05-23 22:17:36 - 2024-05-24 01:17:35 UTC)
  Soundings   1692576, valid 1649432 (97.45 %)
  Depth       2784.7 - 3236.7 m (below waterline)
  Attitude    1080381 samples (100 Hz), roll -0.50..+0.63 deg, pitch -0.95..-0.15 deg
  SVP         66 points to 12000 m, surface 1541.1 m/s, profile time 2020-12-17 00:01:04 UTC
  Installation (vessel frame, m / deg)
    TX transducer  X   17.566 Y   -0.555 Z    7.115  R  -0.546 P   0.912 H   0.143
    RX transducer  X   15.455 Y   -0.005 Z    7.149  R  -0.209 P   0.522 H   0.210
```

See [data/README.md](data/README.md) for data source, licence and citation.

## About the author

**Jakob Hatland**, *[your background: education, survey/offshore experience, what you are looking for]*

I work with positioning, sensor fusion and hydrographic data. Related projects:
*[link to swarm-relative-positioning and other repos]*

[LinkedIn](https://www.linkedin.com/in/your-profile) · [GitHub](https://github.com/jakobhatland-sys)

## Licence

Code: MIT. Data: CC0 1.0 (Fugro / NOAA NCEI), not for navigation.
