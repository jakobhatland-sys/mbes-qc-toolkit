# mbes-qc-toolkit

**Raw multibeam data in, survey QC report out.** A Python pipeline that reads raw Kongsberg `.all`
files byte by byte, georeferences and grids the soundings, and runs the quality checks a hydrographic
surveyor does before data is delivered, measured against IHO S-44.

![Swath ribbon, lines 0334–0336](docs/img/overview.png)

*Nine hours of transit data from the survey vessel **Fugro Brasilis** (Kongsberg EM302, Gulf of
Mexico, 2 800–3 200 m depth). 4.8 million soundings along about 140 km of track, gridded at 50 m and shown
as a hillshade along the track. The dark specks are fliers, see [Findings](#findings).*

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

What the pipeline has found so far in lines 0333–0336, written as I would in a survey QC note.

**1. Sound velocity profile is 3.5 years old, but did not cause refraction errors here.**
The SVP stored in all four raw files is dated 2020-12-17 and was extended by SIS to 12 000 m. The lines
were logged in May 2024. On a shelf survey that would fail QC outright (test C1). In this case the
depth residual vs. beam angle stays within ±0.7 m (≈0.02 % of depth) across the swath, with no
"smile" or "frown". The reason is that at 3 km depth the EM302 only reaches about ±27°, where
refraction errors from a wrong profile are small. The transducer sound speed (1542.5 m/s) is within
1.4 m/s of the profile surface value (test C2: pass).

**2. Fliers remain after real-time cleaning.**
0.12 % of the valid soundings (5 671 of 4.8 M) lie more than 20 m from their node mean, the worst
484 m too deep. They show as dark pits in the hillshade above. They are not concentrated at nadir.
They cluster around 4–8° and 15–20° from nadir, which points to bottom-detection errors rather than
refraction. This is the input for the flier finder (test D4), and the result will be compared with
what Fugro flagged in its processed GSF (test F2).

**3. Coverage is depth-limited.**
The swath is 2.95 km wide, 1.0 × water depth. For a full-coverage survey at this depth, line spacing
must stay below about 2.5 km to get overlap. 98.6 % of 50 m nodes have ≥ 5 soundings (test E2: pass).

**4. Well inside IHO S-44 Order 2.**
The median node standard deviation is 0.053 % of depth (≈ 1.6 m at 3 000 m). The S-44 Order 2
limit at that depth is TVU = √(1.0² + (0.023 · 3000)²) ≈ 69 m.

**5. Raw data integrity is clean.**
Lines 0333–0336: 415 137 datagrams, 0 checksum errors, no truncation. The same SVP (2020-12-17)
is used in all four lines. Line 0334 has 97.45 % valid beams, matching MB-System `mbinfo`.

![QC panel](docs/img/qc_panel.png)

*Left: soundings per 50 m node. Middle: node standard deviation as a percentage of depth. Right:
depth residual vs. beam angle, median and 16–84 percentile band.*

## Pipeline

| Step | Content | Status |
|---|---|---|
| 1. Decode | Own parser for Kongsberg `.all` datagrams (XYZ88, position, attitude, SVP, installation parameters), checksum-verified, counts match MB-System `mbinfo` | **done** |
| 2. Georeference | Position interpolated to ping time, UTM projection, rotation by heading, transducer depth | **done** |
| 3. Grid | Binned mean, std and density per node | **done** (CUBE-style uncertainty surface planned) |
| 4. QC | TPU per sounding, IHO S-44 TVU/THU per order, flier finder, holidays, beam-wise bias | in progress |
| 5. Report | Jinja2 → PDF survey QC report + `qc_results.json` | planned |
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
