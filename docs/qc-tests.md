# QC test catalogue

Every test is a standalone function with its own unit tests, a pass/fail criterion and a figure
for the report. The column *Industry counterpart* names the commercial or open tool that does the
same job (inspired by the [QA4MBES software list](https://github.com/frontiersi/qa4mbes-software-list)).

Data availability: the demo set (Fugro Brasilis FBR20240522, lines 0334–0336) is a deep-water
transit with no line overlap. Tests marked **(overlap)** need crosslines or overlapping lines and are
run on a separate subset once one is identified.

**Implemented** (`src/mbes_qc/qc/`, run with `mbes-qc run`): A1, A2, A3, A4, A5, C1, C2, C3, D2,
D4, D5, E2, E3, E5. The others are planned.

## A. Raw data and acquisition

| ID | Test | Method | Pass criterion | Industry counterpart |
|---|---|---|---|---|
| A1 | Datagram integrity | Parse every datagram, check STX/ETX, length and checksum; count by type | 0 corrupt datagrams | SIS QA, MB-System `mbinfo` |
| A2 | Time continuity | Ping, position and attitude time series: gaps, duplicates, non-monotonic time | No gap > 2× nominal interval | SIS QA |
| A3 | Sensor rates and latency | Position/attitude rate, time offset between ping and nearest attitude sample | Attitude ≥ 50 Hz, position ≥ 1 Hz | Qinsy, PosPac |
| A4 | Installation parameters | Decode `I` datagram: lever arms, mounting angles, active sensors; diff between files | Identical across the survey | SIS, Caris vessel config |
| A5 | Ping/swath summary | Pings, beams, valid-beam ratio, swath width vs. depth (coverage ratio) | Valid beams ≥ 95 % | MB-System `mbinfo` |

## B. Navigation and motion

| ID | Test | Method | Pass criterion | Industry counterpart |
|---|---|---|---|---|
| B1 | Position jumps | Speed and acceleration from position; flag non-physical values | No speed > vessel max | PosPac, Qinsy |
| B2 | Heading vs. course over ground | Crab angle statistics | Within expected crab range | Qinsy |
| B3 | Attitude statistics | Roll/pitch/heave spectra and ranges; sea-state summary | Informational | SIS QA |
| B4 | GNSS quality | Fix type, satellites, HDOP from position datagram | ≥ required fix quality | PosPac |

## C. Sound velocity and refraction

| ID | Test | Method | Pass criterion | Industry counterpart |
|---|---|---|---|---|
| C1 | SVP coverage | Profile depth vs. water depth; profile age | Profile reaches ≥ survey depth or extended | Caris, Qinsy |
| C2 | Surface sound speed | Transducer SV vs. SVP at transducer depth | Δ < 2 m/s | SIS QA |
| C3 | Refraction artefact ("smile/frown") | Each ping detrended with its own across-track line, residuals stacked by beam angle over all pings (seabed curvature averages out, refraction does not) | Bias vs. nadir < ¼ TVU (project-defined) | HydrOffice, Caris |

## D. Soundings and uncertainty

| ID | Test | Method | Pass criterion | Industry counterpart |
|---|---|---|---|---|
| D1 | TPU per sounding | Simplified Hare et al. (1995) model: range, angle, attitude, SV, heave, tide | Informational input to D2 | Caris TPU, Qimera |
| D2 | IHO S-44 TVU per order | `TVU_max = sqrt(a² + (b·d)²)`; share of soundings within limit | ≥ 95 % within limit | QC Tools, Caris |
| D3 | THU per order | Horizontal TPU vs. S-44 THU limit | ≥ 95 % within limit | QC Tools |
| D4 | Fliers / spikes | Distance from node median > max(5 σ_node (1.4826·MAD), ¼ TVU); grid-level Laplacian / curvature checks planned | Flagged soundings listed | HydrOffice Flier Finder |
| D5 | Beam-wise statistics | Depth std and bias per beam number, port vs. starboard | Symmetric, no beam outliers | SIS QA, Beamworx |

## E. Grid and surface

| ID | Test | Method | Pass criterion | Industry counterpart |
|---|---|---|---|---|
| E1 | Gridding | Weighted mean and CUBE-inspired estimate: depth, std, density, uncertainty layers → GeoTIFF | – | CUBE (CCOM/JHC), Caris |
| E2 | Sounding density | Soundings per node | ≥ 95 % of nodes with ≥ 5 soundings (NOAA HSSD) | QA4MBES `testdensity`, QC Tools Grid QA |
| E3 | Holidays (coverage gaps) | Connected empty nodes vs. minimum feature size for order | No holidays above size limit | HydrOffice Holiday Finder |
| E4 | Coverage of planned area | Survey footprint polygon vs. planned area | ≥ required % covered | QA4MBES `testcoverage` |
| E5 | Grid uncertainty vs. S-44 | Node uncertainty layer vs. TVU limit at node depth | ≥ 95 % of nodes pass | QC Tools Grid QA |

## F. Independent checks

| ID | Test | Method | Pass criterion | Industry counterpart |
|---|---|---|---|---|
| F1 | Reference surface difference | Our grid minus Fugro level_02 grid; mean, std, percentiles, map | Mean ≈ 0, 95th pct < TVU | Caris surface difference |
| F2 | Reprocessing difference | Our soundings vs. Fugro processed GSF, beam by beam | Explains processing choices | – |
| F3 | Crossline analysis **(overlap)** | Crossline vs. mainline surface, statistics per beam angle (S-44 annex) | Within TVU per order | Caris QC Report, Qimera |
| F4 | Patch test **(overlap)** | Estimate latency, roll, pitch and yaw biases by least squares on overlapping/reciprocal lines | Residual biases ≈ 0 | Beamworx AutoPatch |
| F5 | Line-to-line overlap consistency **(overlap)** | Depth difference in overlap zones | Within TVU | SIS QA |

## G. Report

| ID | Output |
|---|---|
| G1 | PDF: survey summary, sensor and installation table, maps (hillshade, density, uncertainty, holidays, fliers), per-test pass/fail table per S-44 order |
| G2 | Machine-readable `qc_results.json` for CI and comparison between runs |

## References

- IHO S-44 ed. 6.1.0 (2022), *Standards for Hydrographic Surveys*
- Hare, Godin & Mayer (1995), *Accuracy estimation of Canadian swath and sweep sounding systems*
- Calder & Mayer (2003), *Automatic processing of high-rate, high-density multibeam echosounder data* (CUBE)
- NOAA Hydrographic Surveys Specifications and Deliverables (HSSD)
- Kongsberg EM datagram formats (`.all`), doc. 850-160692
