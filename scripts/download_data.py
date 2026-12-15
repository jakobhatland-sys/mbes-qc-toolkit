"""Download Fugro Brasilis EM302 survey lines from the NOAA DCDB bucket on AWS Open Data.

Anonymous HTTPS, no AWS account needed. Standard library only.

Examples
--------
    python scripts/download_data.py --list
    python scripts/download_data.py                       # demo subset (see DEMO_LINES)
    python scripts/download_data.py --lines 0333 --products raw
    python scripts/download_data.py --lines 0334 0335 --products raw processed grid

Products
--------
    raw        level_00 Kongsberg .all (EM302, as logged)
    processed  level_01 Fugro-processed .gsf (reference for our own processing)
    grid       level_02 Fugro GeoTIFF grid (reference surface)
    meta       cruise metadata JSON
"""
from __future__ import annotations

import argparse
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

BUCKET_URL = "https://noaa-dcdb-bathymetry-pds.s3.amazonaws.com"
CRUISE_PREFIX = "mb/ships/fugro_brasilis/FBR20240522/"
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}

# Three consecutive deep-water lines in the Gulf of Mexico (~2.8-3.2 km depth), ~415 MB raw.
DEMO_LINES = ["0334", "0335", "0336"]

PRODUCT_FILTERS = {
    "raw": lambda k: "/level_00/" in k and k.endswith(".all"),
    "processed": lambda k: "/level_01/" in k and k.endswith(".gsf"),
    "grid": lambda k: "/level_02/" in k and k.endswith((".tiff", ".tfw")),
    "meta": lambda k: "/metadata/" in k and k.endswith(".json"),
}
PER_LINE = {"raw", "processed"}


def list_objects(prefix: str) -> list[tuple[str, int]]:
    """List all keys under prefix using S3 ListObjectsV2 (paginated)."""
    out: list[tuple[str, int]] = []
    token = None
    while True:
        q = {"list-type": "2", "prefix": prefix}
        if token:
            q["continuation-token"] = token
        url = f"{BUCKET_URL}/?{urllib.parse.urlencode(q)}"
        with urllib.request.urlopen(url, timeout=60) as r:
            root = ET.fromstring(r.read())
        for c in root.findall("s3:Contents", NS):
            out.append((c.findtext("s3:Key", namespaces=NS), int(c.findtext("s3:Size", namespaces=NS))))
        if root.findtext("s3:IsTruncated", namespaces=NS) != "true":
            return out
        token = root.findtext("s3:NextContinuationToken", namespaces=NS)


def line_id(key: str) -> str:
    return Path(key).name.split("_", 1)[0]


def download(key: str, size: int, dest: Path) -> None:
    target = dest / Path(key).relative_to(CRUISE_PREFIX)
    if target.exists() and target.stat().st_size == size:
        print(f"  skip (exists)  {target.name}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    url = f"{BUCKET_URL}/{urllib.parse.quote(key)}"
    done = 0
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            print(f"\r  {target.name}  {done / 1e6:8.1f} / {size / 1e6:.1f} MB", end="", flush=True)
    print()
    if tmp.stat().st_size != size:
        raise IOError(f"Size mismatch for {key}")
    tmp.replace(target)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lines", nargs="+", default=DEMO_LINES, help="line numbers, e.g. 0334 0335 (default: demo set)")
    p.add_argument("--products", nargs="+", default=["raw", "processed", "meta"], choices=PRODUCT_FILTERS)
    p.add_argument("--dest", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "FBR20240522")
    p.add_argument("--list", action="store_true", help="list available raw lines and exit")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)

    objects = list_objects(CRUISE_PREFIX)

    if a.list:
        for k, s in sorted(o for o in objects if PRODUCT_FILTERS["raw"](o[0])):
            print(f"{line_id(k)}  {s / 1e6:9.1f} MB  {Path(k).name}")
        return 0

    wanted = set(a.lines)
    sel = [
        (k, s) for k, s in objects
        if any(PRODUCT_FILTERS[prod](k) and (prod not in PER_LINE or line_id(k) in wanted) for prod in a.products)
    ]
    total = sum(s for _, s in sel)
    print(f"{len(sel)} files, {total / 1e6:.1f} MB -> {a.dest}")
    if a.dry_run:
        for k, s in sel:
            print(f"  {s / 1e6:9.1f} MB  {k}")
        return 0
    for k, s in sel:
        download(k, s, a.dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
