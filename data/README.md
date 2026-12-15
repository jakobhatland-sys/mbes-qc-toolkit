# Data

Raw data is not stored in git. Fetch it with:

```
python scripts/download_data.py --dry-run   # show what will be downloaded
python scripts/download_data.py             # demo subset: lines 0334-0336
```

## Source

| | |
|---|---|
| Cruise | FBR20240522, *Transit United States* (Gulf of Mexico) |
| Vessel | Fugro Brasilis |
| Sonar | Kongsberg EM302 (30 kHz), 432 beams/ping (dual swath) |
| Depth | ~2.8–3.2 km on the demo lines |
| Archive | NOAA NCEI / IHO DCDB, AWS Open Data bucket `noaa-dcdb-bathymetry-pds` |
| Path | `mb/ships/fugro_brasilis/FBR20240522/` |
| Sponsor | Fugro (data donated to Seabed 2030) |
| Licence | CC0 1.0. Not to be used for navigation. |

## Products in the archive

| Level | Content | Use in this project |
|---|---|---|
| `level_00` | 89 raw `.all` files, 29 GB | input to our own parser and processing |
| `level_01` | Fugro-processed `.gsf`, 21 GB | reference: compare our soundings with Fugro's |
| `level_02` | Fugro GeoTIFF grid, 104 MB | reference surface for difference QC |

## Local layout

```
data/FBR20240522/
  metadata/level_00/*.json
  multibeam/level_00/FBR20240522_RAW_EM302/*.all
  multibeam/level_01/FBR20240522_PROCESSED_EM302_FUGRO/*.gsf
  multibeam/level_02/...
```

## Citation

Fugro (2025). Multibeam bathymetry, cruise FBR20240522, Fugro Brasilis, Kongsberg EM302.
NOAA National Centers for Environmental Information. Accessed via AWS Open Data, `s3://noaa-dcdb-bathymetry-pds`.
