"""Make the README figures from the demo lines.

    python scripts/make_figures.py                # lines 0334-0336, 50 m grid
    python scripts/make_figures.py --cell 30

Writes docs/img/overview.png and docs/img/qc_panel.png.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LightSource

from mbes_qc.georef import concat, georeference
from mbes_qc.grid import bin_grid
from mbes_qc.io import read_all

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "FBR20240522" / "multibeam" / "level_00" / "FBR20240522_RAW_EM302"
OUT = ROOT / "docs" / "img"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lines", nargs="+", default=["0334", "0335", "0336"])
    ap.add_argument("--cell", type=float, default=50.0)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    files = [next(RAW.glob(f"{ln}_*.all")) for ln in a.lines]
    parts, tracks = [], []
    for f in files:
        print("reading", f.name)
        af = read_all(f)
        s = georeference(af, crs=parts[0].crs if parts else None)
        parts.append(s)
        nadir = np.abs(s.acrosstrack) < 50
        tracks.append((f.name[:4], s.easting[nadir][::200], s.northing[nadir][::200]))
    s = concat(parts)
    print(f"{len(s)} valid soundings, CRS {s.crs.to_string()}")

    g = bin_grid(s.easting, s.northing, s.depth, a.cell)
    ext_km = [(g.extent[0] - g.x0) / 1e3, (g.extent[1] - g.x0) / 1e3,
              (g.extent[2] - g.y0) / 1e3, (g.extent[3] - g.y0) / 1e3]

    # --- overview: the 120 km swath as a ribbon, rotated into the along-track frame --------------
    # Principal direction of the track -> rotate so the ribbon runs left to right, then cut it into rows.
    e_c, n_c = s.easting - s.easting.mean(), s.northing - s.northing.mean()
    _, _, vt = np.linalg.svd(np.c_[e_c[::500], n_c[::500]], full_matrices=False)
    ux, uy = vt[0]
    if ux < 0:
        ux, uy = -ux, -uy
    along = e_c * ux + n_c * uy
    across = -e_c * uy + n_c * ux
    along -= along.min()
    r = bin_grid(along, across, s.depth, a.cell)
    dmin, dmax = np.nanpercentile(r.mean, [1, 99])
    ls = LightSource(azdeg=315, altdeg=35)
    filled = np.where(np.isnan(r.mean), np.nanmean(r.mean), r.mean)
    rgb = ls.shade(-filled, cmap=plt.cm.viridis, blend_mode="soft", vert_exag=6, dx=a.cell, dy=a.cell,
                   vmin=-dmax, vmax=-dmin)
    rgb[np.isnan(r.mean)] = 1.0

    nrows = 3
    seg = r.mean.shape[1] // nrows
    fig, axs = plt.subplots(nrows, 1, figsize=(13, 1.6 * nrows + 1.2), dpi=150)
    y_km = (r.extent[2] / 1e3, r.extent[3] / 1e3)
    for i, ax in enumerate(axs):
        c0, c1 = i * seg, (i + 1) * seg
        ax.imshow(rgb[:, c0:c1], origin="lower", aspect="equal",
                  extent=(c0 * a.cell / 1e3, c1 * a.cell / 1e3, *y_km))
        ax.set_ylabel("across (km)", fontsize=8)
        ax.tick_params(labelsize=8)
    axs[-1].set_xlabel("Distance along track (km)", fontsize=9)
    sm = plt.cm.ScalarMappable(cmap=plt.cm.viridis_r)
    sm.set_clim(dmin, dmax)
    cb = fig.colorbar(sm, ax=axs, shrink=0.9, pad=0.01, aspect=30)
    cb.set_label("Depth (m)", fontsize=9)
    cb.ax.invert_yaxis()
    fig.suptitle(f"Fugro Brasilis · Kongsberg EM302 · lines {a.lines[0]}–{a.lines[-1]} · Gulf of Mexico · "
                 f"{len(s) / 1e6:.1f} M soundings · {a.cell:.0f} m grid · hillshade ×6", fontsize=10)
    fig.savefig(OUT / "overview.png", bbox_inches="tight")
    plt.close(fig)

    # --- QC panel: density, std as % of depth, beam-angle residual --------------------------------
    ix = ((s.easting - g.x0) // a.cell).astype(int)
    iy = ((s.northing - g.y0) // a.cell).astype(int)
    resid = s.depth - g.mean[iy, ix]
    angle = np.degrees(np.arctan2(s.acrosstrack, s.depth))
    bins = np.arange(-30, 31, 1.0)
    k = np.digitize(angle, bins) - 1
    ok = (k >= 0) & (k < len(bins) - 1)
    centres = (bins[:-1] + bins[1:]) / 2
    med = np.array([np.median(resid[ok & (k == i)]) if np.any(ok & (k == i)) else np.nan for i in range(len(centres))])
    p16 = np.array([np.percentile(resid[ok & (k == i)], 16) if np.any(ok & (k == i)) else np.nan for i in range(len(centres))])
    p84 = np.array([np.percentile(resid[ok & (k == i)], 84) if np.any(ok & (k == i)) else np.nan for i in range(len(centres))])

    fig, axs = plt.subplots(1, 3, figsize=(15, 4.4), dpi=150, gridspec_kw={"width_ratios": [1.2, 1.2, 1]})
    cnt = np.where(g.count > 0, g.count, np.nan)
    im = axs[0].imshow(cnt, origin="lower", extent=ext_km, cmap="magma", vmin=0, vmax=np.nanpercentile(cnt, 98))
    fig.colorbar(im, ax=axs[0], shrink=0.7, label="soundings per node")
    frac5 = 100 * np.mean(g.count[g.count > 0] >= 5)
    axs[0].set_title(f"Sounding density, {frac5:.1f} % of nodes ≥ 5 (QC E2)", fontsize=10)

    rel = 100 * g.std / g.mean
    im = axs[1].imshow(rel, origin="lower", extent=ext_km, cmap="inferno", vmin=0, vmax=np.nanpercentile(rel, 98))
    fig.colorbar(im, ax=axs[1], shrink=0.7, label="std / depth (%)")
    axs[1].set_title(f"Node std as % of depth, median {np.nanmedian(rel):.2f} %", fontsize=10)
    for ax in axs[:2]:
        ax.set_aspect("equal")
        ax.set_xlabel("Easting (km)")
    axs[0].set_ylabel("Northing (km)")

    axs[2].fill_between(centres, p16, p84, color="tab:blue", alpha=0.25, label="16–84 percentile")
    axs[2].plot(centres, med, color="tab:blue", lw=1.5, label="median")
    axs[2].axhline(0, color="k", lw=0.6)
    axs[2].set_xlabel("Beam angle (deg, + starboard)")
    axs[2].set_ylabel("Sounding − grid mean (m)")
    axs[2].set_title("Depth residual vs. beam angle (QC C3 / D5)", fontsize=10)
    axs[2].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "qc_panel.png")
    plt.close(fig)

    print(f"nodes {np.sum(g.count > 0)}, >=5 soundings {frac5:.1f} %, median std/depth {np.nanmedian(rel):.3f} %")
    print("residual median range:", np.nanmin(med), np.nanmax(med))
    print("written", OUT)


if __name__ == "__main__":
    main()
