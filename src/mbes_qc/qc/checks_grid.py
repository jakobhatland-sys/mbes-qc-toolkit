"""QC tests on the gridded surface (catalogue group E)."""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from ..grid import Grid
from .result import FAIL, PASS, WARN, QCResult
from .s44 import Order, tvu


def e2_density(g: Grid, min_soundings: int = 5, min_fraction: float = 0.95) -> QCResult:
    """E2: share of occupied nodes with at least `min_soundings` soundings (NOAA HSSD style)."""
    occ = g.count > 0
    frac = float(np.mean(g.count[occ] >= min_soundings))
    return QCResult("E2", "Sounding density", PASS if frac >= min_fraction else FAIL, round(100 * frac, 2),
                    f">= {100 * min_fraction:g} % of nodes with >= {min_soundings} soundings",
                    f"{100 * frac:.2f} % of {int(occ.sum())} nodes have >= {min_soundings} soundings, "
                    f"median {np.median(g.count[occ]):.0f} per {g.cell:g} m node")


def e3_holidays(g: Grid, order: Order, min_nodes: int = 3) -> QCResult:
    """E3: holidays = groups of empty nodes fully enclosed by data.

    Empty nodes connected to the outside of the footprint are not holidays, they are the edge
    of the survey. Only groups of at least `min_nodes` nodes are reported.
    """
    occ = g.count > 0
    enclosed = ndimage.binary_fill_holes(occ) & ~occ
    lab, n = ndimage.label(enclosed)
    sizes = np.bincount(lab.ravel())[1:] if n else np.array([], int)
    big = np.flatnonzero(sizes >= min_nodes) + 1
    centres = ndimage.center_of_mass(enclosed, lab, big) if len(big) else []
    listing = [{"easting": round(g.x0 + (c[1] + 0.5) * g.cell, 1), "northing": round(g.y0 + (c[0] + 0.5) * g.cell, 1),
                "nodes": int(sizes[b - 1])} for b, c in zip(big, centres)]
    if not len(big):
        status = PASS
    else:
        status = FAIL if order.coverage >= 1.0 else WARN
    return QCResult("E3", "Holidays (coverage gaps)", status, len(big),
                    f"no enclosed gap >= {min_nodes} nodes ({min_nodes * g.cell**2 / 1e4:.2f} ha)",
                    f"{n} enclosed empty groups, {len(big)} of >= {min_nodes} nodes; "
                    f"{order.name} requires {100 * order.coverage:g} % coverage",
                    {"holidays": listing[:50]})


def e5_node_uncertainty(g: Grid, order: Order, min_count: int = 5, min_fraction: float = 0.95) -> QCResult:
    """E5: node uncertainty, taken as 1.96 x node std (95 %), vs. S-44 TVU at node depth."""
    m = (g.count >= min_count) & np.isfinite(g.std)
    u95 = 1.96 * g.std[m]
    lim = tvu(g.mean[m], order)
    ratio = u95 / lim
    frac = float(np.mean(ratio <= 1.0))
    return QCResult("E5", f"Node uncertainty vs. TVU ({order.name})", PASS if frac >= min_fraction else FAIL,
                    round(100 * frac, 2), f">= {100 * min_fraction:g} % of nodes with 1.96 sigma <= TVU",
                    f"{100 * frac:.2f} % of nodes pass; median node uses {100 * np.median(ratio):.1f} % of TVU",
                    {"median_ratio": float(np.median(ratio)), "p95_ratio": float(np.percentile(ratio, 95))})
