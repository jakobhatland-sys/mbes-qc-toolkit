"""QC tests on georeferenced soundings (catalogue groups C3 and D).

All tests use the same reference: the median depth of the grid node a sounding falls in,
with a robust spread per node (1.4826 x MAD). The median is used instead of the mean so a few
fliers do not drag the reference surface towards themselves.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..georef import Soundings
from ..grid import Grid
from .result import FAIL, PASS, WARN, QCResult
from .s44 import Order, tvu
from .stats import group_median_mad


@dataclass
class NodeStats:
    """Per-sounding view of its grid node."""
    node: np.ndarray        # flat node index
    median: np.ndarray      # node median depth
    sigma: np.ndarray       # node robust std
    count: np.ndarray       # soundings in node
    residual: np.ndarray    # depth - node median
    angle: np.ndarray       # beam angle from vertical, deg, + starboard


def node_stats(s: Soundings, g: Grid) -> NodeStats:
    nx = g.mean.shape[1]
    ix = ((s.easting - g.x0) // g.cell).astype(np.int64)
    iy = ((s.northing - g.y0) // g.cell).astype(np.int64)
    node = iy * nx + ix
    med, sigma, count = group_median_mad(node, s.depth)
    angle = np.degrees(np.arctan2(s.acrosstrack, s.depth))
    return NodeStats(node, med, sigma, count, s.depth - med, angle)


def d2_tvu_consistency(s: Soundings, ns: NodeStats, order: Order, min_fraction: float = 0.95,
                       min_count: int = 5) -> QCResult:
    """D2: share of soundings within the S-44 TVU of their node median.

    This measures internal consistency (precision). Absolute accuracy needs an independent
    reference, see test F1.
    """
    m = ns.count >= min_count
    lim = tvu(ns.median[m], order)
    within = np.abs(ns.residual[m]) <= lim
    frac = float(within.mean())
    p95 = float(np.percentile(np.abs(ns.residual[m]) / lim, 95))
    return QCResult("D2", f"Soundings within TVU ({order.name})", PASS if frac >= min_fraction else FAIL,
                    round(100 * frac, 3), f">= {100 * min_fraction:g} % within TVU of node median",
                    f"{100 * frac:.3f} % within TVU; 95th percentile uses {100 * p95:.1f} % of the allowed TVU",
                    {"fraction_within": frac, "p95_of_tvu": p95, "soundings_tested": int(m.sum())})


def d4_fliers(s: Soundings, ns: NodeStats, order: Order, k: float = 5.0, tvu_fraction: float = 0.25,
              min_count: int = 5, top: int = 25) -> tuple[QCResult, np.ndarray]:
    """D4: flier finder. A sounding is a flier when it is further from its node median than
    max(k x node robust std, tvu_fraction x TVU). Returns the result and the flier mask."""
    lim = np.maximum(k * ns.sigma, tvu_fraction * tvu(ns.median, order))
    flier = (np.abs(ns.residual) > lim) & (ns.count >= min_count)
    n = int(flier.sum())
    idx = np.flatnonzero(flier)
    worst = idx[np.argsort(-np.abs(ns.residual[idx]))][:top]
    listing = [{"easting": round(float(s.easting[i]), 1), "northing": round(float(s.northing[i]), 1),
                "depth": round(float(s.depth[i]), 1), "residual": round(float(ns.residual[i]), 1),
                "beam": int(s.beam[i]), "angle": round(float(ns.angle[i]), 1)} for i in worst]
    hist, edges = np.histogram(ns.angle[flier], bins=np.arange(-90, 91, 5))
    deep = int(np.sum(ns.residual[flier] > 0))
    summary = (f"{n} fliers ({100 * n / len(flier):.3f} %), {deep} too deep / {n - deep} too shallow"
               + (f", worst {ns.residual[worst[0]]:+.1f} m at beam {s.beam[worst[0]]}" if n else ""))
    res = QCResult("D4", "Flier finder", PASS if n == 0 else WARN, n,
                   f"0 soundings beyond max({k:g} sigma_node, {tvu_fraction:g} x TVU) from node median",
                   summary, {"worst": listing, "angle_histogram": {"edges": edges, "counts": hist}})
    return res, flier


def ping_detrend(s: Soundings, keep: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Residual of every sounding from a straight line fitted across its own ping (depth vs.
    acrosstrack), and the fitted slope per ping. Vectorised with bincount."""
    p, y, z = s.ping[keep], s.acrosstrack[keep], s.depth[keep]
    n = np.bincount(p).astype(float)
    sy, sz = np.bincount(p, y), np.bincount(p, z)
    syy, syz = np.bincount(p, y * y), np.bincount(p, y * z)
    with np.errstate(invalid="ignore", divide="ignore"):
        slope = (n * syz - sy * sz) / (n * syy - sy**2)
        icpt = (sz - slope * sy) / n
    return z - (icpt[p] + slope[p] * y), slope


def c3_beam_angle_bias(s: Soundings, ns: NodeStats, order: Order, exclude: np.ndarray | None = None,
                       bin_deg: float = 2.0, tvu_fraction: float = 0.25) -> QCResult:
    """C3: systematic swath curvature ('smile' / 'frown') from refraction errors.

    On a single line every grid node is seen by roughly the same beams, so a node-based reference
    cannot reveal angle-dependent errors. Instead each ping is detrended with its own straight
    line (removing seabed cross-slope and any roll bias), and the residuals are stacked by beam
    angle over all pings. Real seabed curvature is random from ping to ping and averages out over
    hours of track; a refraction error has the same shape in every ping and remains.

    Criterion (project-defined, S-44 sets none): worst bin bias relative to near-nadir beams
    stays below tvu_fraction x TVU at the median depth. A roll bias cannot be separated from
    seabed cross-slope without reciprocal lines (test F4); the mean ping slope is reported only.
    """
    keep = np.ones(len(s), bool) if exclude is None else ~exclude
    r, slope = ping_detrend(s, keep)
    a = ns.angle[keep]
    edges = np.arange(np.floor(a.min()), np.ceil(a.max()) + bin_deg, bin_deg)
    k = np.digitize(a, edges) - 1
    med = np.full(len(edges) - 1, np.nan)
    for i in range(len(med)):
        sel = r[k == i]
        if len(sel) > 100:
            med[i] = np.median(sel)
    centres = (edges[:-1] + edges[1:]) / 2
    nadir = float(np.nanmedian(med[np.abs(centres) < 5]))
    bias = med - nadir
    worst = int(np.nanargmax(np.abs(bias)))
    depth = float(np.median(ns.median))
    lim = tvu_fraction * float(tvu(depth, order))
    mean_slope_deg = float(np.degrees(np.arctan(np.nanmedian(slope))))
    return QCResult(
        "C3", "Swath curvature (refraction)", PASS if abs(bias[worst]) <= lim else FAIL,
        round(float(bias[worst]), 3), f"|bias| <= {tvu_fraction:g} x TVU = {lim:.2f} m",
        f"worst bias {bias[worst]:+.2f} m at {centres[worst]:+.0f} deg ({100 * abs(bias[worst]) / depth:.3f} % of depth); "
        f"median across-swath slope {mean_slope_deg:+.2f} deg (seabed + roll, not separable on one line)",
        {"angle": centres, "bias": bias, "depth": depth, "median_ping_slope_deg": mean_slope_deg},
    )


def d5_beam_noise(s: Soundings, ns: NodeStats, exclude: np.ndarray | None = None, factor: float = 2.0) -> QCResult:
    """D5: robust residual spread per beam number; flags beams much noisier than the swath median."""
    keep = np.ones(len(s), bool) if exclude is None else ~exclude
    beams, r = s.beam[keep], ns.residual[keep]
    nb = int(beams.max()) + 1
    spread = np.full(nb, np.nan)
    for b in range(nb):
        sel = r[beams == b]
        if len(sel) > 50:
            spread[b] = 1.4826 * np.median(np.abs(sel - np.median(sel)))
    ref = float(np.nanmedian(spread))
    noisy = np.flatnonzero(spread > factor * ref)
    return QCResult("D5", "Beam-wise noise", PASS if len(noisy) == 0 else WARN, len(noisy),
                    f"no beam with spread > {factor:g} x swath median",
                    f"median beam spread {ref:.2f} m, {len(noisy)} noisy beams"
                    + (f" (e.g. {list(noisy[:8])})" if len(noisy) else ""),
                    {"spread_per_beam": spread, "noisy_beams": noisy})
