"""Make the README figures from the demo lines.

    python scripts/make_figures.py                # lines 0334-0336, 50 m grid, S-44 Order 2
    python scripts/make_figures.py --cell 30

Writes docs/img/overview.png and docs/img/qc_panel.png.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from mbes_qc.qc import run_qc
from mbes_qc.report.figures import along_track_frame, overview

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "FBR20240522" / "multibeam" / "level_00" / "FBR20240522_RAW_EM302"
OUT = ROOT / "docs" / "img"


def qc_panel(run) -> None:
    res = {r.id: r for r in run.results}
    s, g, fl = run.soundings, run.grid, run.fliers
    along, across = along_track_frame(s.easting, s.northing)

    fig = plt.figure(figsize=(15, 7.5), dpi=150)
    gs = fig.add_gridspec(2, 3, height_ratios=[0.7, 1.1], hspace=0.4, wspace=0.28)

    # (a) flier positions along the ribbon
    ax = fig.add_subplot(gs[0, :])
    clean = ~fl
    ax.scatter(along[clean][::400] / 1e3, across[clean][::400] / 1e3, s=0.2, c="0.8", rasterized=True)
    sc = ax.scatter(along[fl] / 1e3, across[fl] / 1e3, s=2, c=run.node.residual[fl], cmap="coolwarm",
                    vmin=-50, vmax=50, rasterized=True)
    fig.colorbar(sc, ax=ax, pad=0.01, label="residual (m, + = too deep)")
    ax.set_xlabel("Distance along track (km)")
    ax.set_ylabel("across (km, exaggerated)")
    ax.set_title(f"D4 flier finder: {res['D4'].summary}", fontsize=10, loc="left")

    # (b) flier count by beam angle
    ax = fig.add_subplot(gs[1, 0])
    h = res["D4"].details["angle_histogram"]
    edges, counts = np.asarray(h["edges"]), np.asarray(h["counts"])
    m = (edges[:-1] >= -35) & (edges[1:] <= 35)
    ax.bar(edges[:-1][m] + 2.5, counts[m], width=4.5, color="tab:red")
    ax.set_xlabel("Beam angle (deg, + starboard)")
    ax.set_ylabel("fliers")
    ax.set_title("D4: fliers by beam angle", fontsize=10)

    # (c) swath curvature
    ax = fig.add_subplot(gs[1, 1])
    c3 = res["C3"].details
    ax.plot(c3["angle"], c3["bias"], "o-", ms=3, color="tab:blue")
    lim = 0.25 * float(np.sqrt(run.order.a**2 + (run.order.b * c3["depth"]) ** 2))
    ax.axhline(0, color="k", lw=0.6)
    ax.set_ylim(-2, 2)
    ax.set_xlabel("Beam angle (deg, + starboard)")
    ax.set_ylabel("bias vs. nadir (m)")
    ax.set_title(f"C3 swath curvature, limit ±{lim:.0f} m (off scale)", fontsize=10)

    # (d) sounding density histogram
    ax = fig.add_subplot(gs[1, 2])
    cnt = g.count[g.count > 0]
    ax.hist(cnt, bins=np.arange(0, np.percentile(cnt, 99.5) + 2), color="tab:green")
    ax.axvline(5, color="k", ls="--", lw=1)
    ax.text(5.5, ax.get_ylim()[1] * 0.9, "min 5", fontsize=8)
    ax.set_xlabel(f"soundings per {g.cell:.0f} m node")
    ax.set_ylabel("nodes")
    ax.set_title(f"E2 density: {res['E2'].value} % of nodes ≥ 5", fontsize=10)

    fig.savefig(OUT / "qc_panel.png", bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", nargs="+", default=["0334", "0335", "0336"])
    ap.add_argument("--cell", type=float, default=50.0)
    ap.add_argument("--order", default="2")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    files = [next(RAW.glob(f"{ln}_*.all")) for ln in a.lines]
    run = run_qc(files, order=a.order, cell=a.cell)
    title = (f"Fugro Brasilis · Kongsberg EM302 · lines {a.lines[0]}–{a.lines[-1]} · Gulf of Mexico · "
             f"{len(run.soundings) / 1e6:.1f} M soundings · {a.cell:.0f} m grid · hillshade ×6")
    overview(run, OUT / "overview.png", title)
    qc_panel(run)
    print("written", OUT)


if __name__ == "__main__":
    main()
