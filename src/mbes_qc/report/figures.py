"""Figures for the QC report. Every function takes a QCRun and writes one PNG."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LightSource

from ..grid import bin_grid
from ..qc.s44 import tvu

DPI = 150


def along_track_frame(e: np.ndarray, n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Rotate coordinates so the principal track direction runs along x (m from start)."""
    ec, nc = e - e.mean(), n - n.mean()
    _, _, vt = np.linalg.svd(np.c_[ec[::500], nc[::500]], full_matrices=False)
    ux, uy = vt[0] if vt[0][0] >= 0 else -vt[0]
    along = ec * ux + nc * uy
    return along - along.min(), -ec * uy + nc * ux


def _ribbon_rows(fig_w: float, grid_shape: tuple[int, int], nrows: int | None, cell: float):
    if nrows is None:  # about 50 km per row, at most 3 rows
        nrows = int(np.clip(round(grid_shape[1] * cell / 50_000), 1, 3))
    fig, axs = plt.subplots(nrows, 1, figsize=(fig_w, 1.5 * nrows + 1.0), dpi=DPI)
    return fig, np.atleast_1d(axs), grid_shape[1] // nrows


def overview(run, path: Path, title: str | None = None, nrows: int | None = None) -> Path:
    """The whole swath as a ribbon in the along-track frame, cut into rows, with hillshade.
    Uses all valid soundings, fliers included, so they are visible."""
    s, cell = run.soundings, run.grid.cell
    along, across = along_track_frame(s.easting, s.northing)
    r = bin_grid(along, across, s.depth, cell)
    dmin, dmax = np.nanpercentile(r.mean, [1, 99])
    filled = np.where(np.isnan(r.mean), np.nanmean(r.mean), r.mean)
    rgb = LightSource(azdeg=315, altdeg=35).shade(-filled, cmap=plt.cm.viridis, blend_mode="soft", vert_exag=6,
                                                   dx=cell, dy=cell, vmin=-dmax, vmax=-dmin)
    rgb[np.isnan(r.mean)] = 1.0

    fig, axs, seg = _ribbon_rows(13, r.mean.shape, nrows, cell)
    y_km = (r.extent[2] / 1e3, r.extent[3] / 1e3)
    for i, ax in enumerate(axs):
        c0, c1 = i * seg, (i + 1) * seg
        ax.imshow(rgb[:, c0:c1], origin="lower", aspect="equal", extent=(c0 * cell / 1e3, c1 * cell / 1e3, *y_km))
        ax.set_ylabel("across (km)", fontsize=8)
        ax.tick_params(labelsize=8)
    axs[-1].set_xlabel("Distance along track (km)", fontsize=9)
    sm = plt.cm.ScalarMappable(cmap=plt.cm.viridis_r)
    sm.set_clim(dmin, dmax)
    cb = fig.colorbar(sm, ax=axs, shrink=0.9, pad=0.01, aspect=30)
    cb.set_label("Depth (m)", fontsize=9)
    cb.ax.invert_yaxis()
    if title:
        fig.suptitle(title, fontsize=10)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def uncertainty_ribbon(run, path: Path, nrows: int | None = None) -> Path:
    """Node 95 % uncertainty (1.96 sigma) as a fraction of S-44 TVU, along the track (test E5)."""
    s, fl, cell = run.soundings, run.fliers, run.grid.cell
    along, across = along_track_frame(s.easting[~fl], s.northing[~fl])
    r = bin_grid(along, across, s.depth[~fl], cell)
    ratio = 1.96 * r.std / tvu(r.mean, run.order)
    ratio[r.count < 5] = np.nan
    fig, axs, seg = _ribbon_rows(13, ratio.shape, nrows, cell)
    y_km = (r.extent[2] / 1e3, r.extent[3] / 1e3)
    vmax = max(0.2, float(np.nanpercentile(ratio, 99)))
    for i, ax in enumerate(axs):
        c0, c1 = i * seg, (i + 1) * seg
        im = ax.imshow(ratio[:, c0:c1], origin="lower", aspect="equal", cmap="magma", vmin=0, vmax=vmax,
                       extent=(c0 * cell / 1e3, c1 * cell / 1e3, *y_km))
        ax.set_ylabel("across (km)", fontsize=8)
        ax.tick_params(labelsize=8)
    axs[-1].set_xlabel("Distance along track (km)", fontsize=9)
    cb = fig.colorbar(im, ax=axs, shrink=0.9, pad=0.01, aspect=30)
    cb.set_label(f"1.96σ / TVU ({run.order.name})", fontsize=9)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def fliers(run, path: Path) -> Path:
    """Flier positions along the track (top) and their beam-angle distribution (bottom)."""
    res = {r.id: r for r in run.results}
    s, fl = run.soundings, run.fliers
    along, across = along_track_frame(s.easting, s.northing)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 6.5), dpi=DPI, gridspec_kw={"height_ratios": [1, 1]})
    clean = ~fl
    a1.scatter(along[clean][::400] / 1e3, across[clean][::400] / 1e3, s=0.2, c="0.8", rasterized=True)
    sc = a1.scatter(along[fl] / 1e3, across[fl] / 1e3, s=2, c=run.node.residual[fl], cmap="coolwarm",
                    vmin=-50, vmax=50, rasterized=True)
    fig.colorbar(sc, ax=a1, pad=0.01, label="residual (m, + = too deep)")
    a1.set_xlabel("Distance along track (km)")
    a1.set_ylabel("across (km, exaggerated)")
    a1.set_title("Flier positions", fontsize=10, loc="left")
    h = res["D4"].details["angle_histogram"]
    edges, counts = np.asarray(h["edges"]), np.asarray(h["counts"])
    lo, hi = np.floor(run.node.angle.min() / 5) * 5, np.ceil(run.node.angle.max() / 5) * 5
    m = (edges[:-1] >= lo) & (edges[1:] <= hi)
    a2.bar(edges[:-1][m] + 2.5, counts[m], width=4.5, color="tab:red")
    a2.set_xlabel("Beam angle (deg, + starboard)")
    a2.set_ylabel("fliers per 5°")
    a2.set_title("Fliers by beam angle", fontsize=10, loc="left")
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def curvature(run, path: Path) -> Path:
    """Stacked swath curvature relative to near-nadir beams (test C3)."""
    c3 = {r.id: r for r in run.results}["C3"].details
    ang, bias = np.asarray(c3["angle"], float), np.asarray(c3["bias"], float)
    lim = 0.25 * float(tvu(c3["depth"], run.order))
    fig, ax = plt.subplots(figsize=(6, 3.6), dpi=DPI)
    ax.plot(ang, bias, "o-", ms=3, color="tab:blue", label="median bias vs. nadir")
    ax.axhline(0, color="k", lw=0.6)
    span = max(2.0, 1.5 * np.nanmax(np.abs(bias)))
    if lim < span:
        for sgn in (-1, 1):
            ax.axhline(sgn * lim, color="tab:red", ls="--", lw=1)
    ax.set_ylim(-span, span)
    ax.set_xlabel("Beam angle (deg, + starboard)")
    ax.set_ylabel("bias (m)")
    ax.set_title(f"Swath curvature; limit ±{lim:.1f} m" + (" (off scale)" if lim >= span else ""), fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def svp(run, path: Path) -> Path:
    """Sound speed profile (upper water column) and transducer sound speed vs. profile over time."""
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 3.8), dpi=DPI, gridspec_kw={"width_ratios": [1, 2]})
    shown = set()
    for f in run.files:
        for p in f.svp:
            if p["time"] in shown:
                continue
            shown.add(p["time"])
            m = p["depth"] <= max(3500, 1.1 * float(np.max(run.soundings.depth)))
            a1.plot(p["sound_speed"][m], p["depth"][m], ".-", ms=3)
    a1.invert_yaxis()
    a1.set_xlabel("Sound speed (m/s)")
    a1.set_ylabel("Depth (m)")
    a1.set_title("SVP used by SIS", fontsize=10)
    t0 = min(f.pings["time"][0] for f in run.files)
    for f in run.files:
        if not f.svp:
            continue
        p = max(f.svp, key=lambda q: q["time"])
        prof = np.interp(f.pings["tx_depth"], p["depth"], p["sound_speed"])
        th = (f.pings["time"] - t0) / 3600
        a2.plot(th, f.pings["sound_speed"], lw=0.8, color="tab:blue")
        a2.plot(th, prof, lw=0.8, color="tab:orange")
    a2.plot([], [], color="tab:blue", label="transducer probe")
    a2.plot([], [], color="tab:orange", label="profile at transducer depth")
    a2.legend(fontsize=8)
    a2.set_xlabel("Hours since start")
    a2.set_ylabel("Sound speed (m/s)")
    a2.set_title("Surface sound speed (test C2)", fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def density(run, path: Path) -> Path:
    g = run.grid
    cnt = g.count[g.count > 0]
    fig, ax = plt.subplots(figsize=(6, 3.6), dpi=DPI)
    ax.hist(cnt, bins=np.arange(0, np.percentile(cnt, 99.5) + 2), color="tab:green")
    ax.axvline(5, color="k", ls="--", lw=1)
    ax.set_xlabel(f"Soundings per {g.cell:.0f} m node")
    ax.set_ylabel("Nodes")
    ax.set_title("Sounding density (test E2)", fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def attitude(run, path: Path) -> Path:
    """Roll, pitch and heave over the survey: sea state and sensor sanity (test B3)."""
    t0 = min(f.pings["time"][0] for f in run.files)
    fig, axs = plt.subplots(3, 1, figsize=(11, 4.5), dpi=DPI, sharex=True)
    for f in run.files:
        a = f.attitude
        th = (a["time"][::10] - t0) / 3600
        for ax, key in zip(axs, ("roll", "pitch", "heave")):
            ax.plot(th, a[key][::10], lw=0.4, color="tab:blue")
    for ax, lab in zip(axs, ("roll (°)", "pitch (°)", "heave (m)")):
        ax.set_ylabel(lab, fontsize=8)
        ax.tick_params(labelsize=8)
    axs[-1].set_xlabel("Hours since start")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def all_figures(run, outdir: Path, title: str | None = None) -> dict[str, Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    return {
        "overview": overview(run, outdir / "overview.png", title),
        "uncertainty": uncertainty_ribbon(run, outdir / "uncertainty.png"),
        "fliers": fliers(run, outdir / "fliers.png"),
        "curvature": curvature(run, outdir / "curvature.png"),
        "svp": svp(run, outdir / "svp.png"),
        "density": density(run, outdir / "density.png"),
        "attitude": attitude(run, outdir / "attitude.png"),
    }
