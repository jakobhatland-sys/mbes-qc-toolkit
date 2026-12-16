"""Command-line entry point.

    mbes-qc info <file.all> [...]   datagram integrity and ping/sensor summary
    mbes-qc run <dir>               full QC pipeline (not implemented yet)
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import numpy as np

from .io.kongsberg_all import DATAGRAM_NAMES, read_all


def _ts(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def info(path: Path) -> None:
    a = read_all(path)
    r = a.integrity
    print(f"\n{path.name}  (EM{a.model}, {r.file_size / 1e6:.1f} MB)")
    print(f"  Integrity   {'OK' if r.ok else 'FAIL'}: {r.total} datagrams, bad STX {r.bad_stx}, "
          f"bad ETX {r.bad_etx}, bad checksum {r.bad_checksum}, truncated tail {r.truncated_tail} B")
    for k, n in sorted(r.counts.items()):
        print(f"    0x{k:02X} {chr(k)!r:5} {DATAGRAM_NAMES.get(k, '?'):34} {n:8d}")

    if a.n_pings:
        p, s = a.pings, a.soundings
        v = s["valid"]
        depth = s["z"] + np.repeat(p["tx_depth"], p["n_beams"])
        dur = p["time"][-1] - p["time"][0]
        print(f"  Pings       {a.n_pings} over {dur / 3600:.2f} h ({_ts(p['time'][0])} - {_ts(p['time'][-1])} UTC)")
        print(f"  Soundings   {len(v)}, valid {v.sum()} ({100 * v.mean():.2f} %)")
        print(f"  Depth       {depth[v].min():.1f} - {depth[v].max():.1f} m (below waterline)")
        width = s["y"][v].max() - s["y"][v].min()
        print(f"  Swath       {width:.0f} m, {width / np.median(depth[v]):.1f} x depth")
    if a.position:
        lat, lon = a.position["lat"], a.position["lon"]
        print(f"  Position    {len(lat)} fixes, lat {lat.min():.4f}..{lat.max():.4f}, "
              f"lon {lon.min():.4f}..{lon.max():.4f}")
    if a.attitude:
        at = a.attitude
        rate = (len(at["time"]) - 1) / (at["time"][-1] - at["time"][0])
        print(f"  Attitude    {len(at['time'])} samples ({rate:.0f} Hz), roll {at['roll'].min():+.2f}..{at['roll'].max():+.2f}"
              f" deg, pitch {at['pitch'].min():+.2f}..{at['pitch'].max():+.2f} deg, heave {at['heave'].min():+.2f}"
              f"..{at['heave'].max():+.2f} m")
    for svp in a.svp:
        print(f"  SVP         {len(svp['depth'])} points to {svp['depth'].max():.0f} m, "
              f"surface {svp['sound_speed'][0]:.1f} m/s, profile time {_ts(svp['time'])} UTC")
    ins = a.installation
    if ins:
        print("  Installation (vessel frame, m / deg)")
        for name, pre in (("TX transducer", "S1"), ("RX transducer", "S2"), ("Attitude 1", "MS"), ("Position 1", "P1")):
            vals = [ins.get(pre + c, "-") for c in "XYZRPH"]
            print(f"    {name:14} X {vals[0]:>8} Y {vals[1]:>8} Z {vals[2]:>8}  R {vals[3]:>7} P {vals[4]:>7} H {vals[5]:>7}")
        print(f"    Waterline Z {ins.get('WLZ', '-')}, software {ins.get('OSV', '-')}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mbes-qc")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("info", help="integrity and content summary of .all files")
    i.add_argument("files", nargs="+", type=Path)
    run = sub.add_parser("run", help="run the QC tests on .all files or a directory of them")
    run.add_argument("inputs", nargs="+", type=Path)
    run.add_argument("--order", default="2", help="IHO S-44 order: exclusive, special, 1a, 1b, 2 (default 2)")
    run.add_argument("--cell", type=float, default=50.0, help="grid node size in m (default 50)")
    run.add_argument("--svp-max-age", type=float, default=24.0, help="max SVP age in hours (default 24)")
    run.add_argument("--out", type=Path, default=Path("output"), help="output directory")
    run.add_argument("--report", action="store_true", help="also write a PDF QC report")
    run.add_argument("--note", action="append", default=[], help="surveyor's remark for the report (repeatable)")
    a = p.parse_args(argv)

    if a.cmd == "info":
        for f in a.files:
            info(f)
        return 0

    from .qc import format_table, run_qc, write_json

    paths = [q for i in a.inputs for q in (sorted(i.glob("*.all")) if i.is_dir() else [i])]
    if not paths:
        print("no .all files found")
        return 1
    r = run_qc(paths, order=a.order, cell=a.cell, svp_max_age_hours=a.svp_max_age)
    print()
    print(format_table(r.results))
    out = a.out / "qc_results.json"
    write_json(r, out)
    print(f"\nwritten {out}")
    if a.report:
        from .report import build_report, load_cruise_metadata

        pdf = build_report(r, a.out / "qc_report.pdf", meta=load_cruise_metadata(paths[0].parent), notes=a.note)
        print(f"written {pdf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
