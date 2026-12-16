"""Robust per-node statistics, vectorised over millions of soundings."""
from __future__ import annotations

import numpy as np


def group_median(groups: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Median of `values` within each group label, returned per element (same length as input).

    Sorts once by (group, value) and picks the middle element(s) of every run.
    """
    order = np.lexsort((values, groups))
    g, v = groups[order], values[order]
    starts = np.flatnonzero(np.r_[True, g[1:] != g[:-1]])
    counts = np.diff(np.r_[starts, len(g)])
    lo = v[starts + (counts - 1) // 2]
    hi = v[starts + counts // 2]
    med_run = 0.5 * (lo + hi)
    out = np.empty(len(values), dtype=float)
    out[order] = np.repeat(med_run, counts)
    return out


def group_median_mad(groups: np.ndarray, values: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-element node median, MAD-based sigma (1.4826 * MAD) and node count."""
    med = group_median(groups, values)
    mad = group_median(groups, np.abs(values - med))
    _, inv, counts = np.unique(groups, return_inverse=True, return_counts=True)
    return med, 1.4826 * mad, counts[inv]
