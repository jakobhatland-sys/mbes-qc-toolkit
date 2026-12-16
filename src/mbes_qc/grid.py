"""Binned gridding of soundings: mean depth, standard deviation and sounding density per node."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Grid:
    x0: float               # west edge of the grid, m
    y0: float               # south edge of the grid, m
    cell: float             # node spacing, m
    mean: np.ndarray        # (ny, nx), NaN where empty; row 0 = south
    std: np.ndarray
    count: np.ndarray

    @property
    def extent(self) -> tuple[float, float, float, float]:
        ny, nx = self.mean.shape
        return (self.x0, self.x0 + nx * self.cell, self.y0, self.y0 + ny * self.cell)


def bin_grid(e: np.ndarray, n: np.ndarray, z: np.ndarray, cell: float) -> Grid:
    """Grid soundings into square cells. Each sounding counts in the cell that contains it."""
    x0 = np.floor(e.min() / cell) * cell
    y0 = np.floor(n.min() / cell) * cell
    ix = ((e - x0) // cell).astype(np.int64)
    iy = ((n - y0) // cell).astype(np.int64)
    nx, ny = int(ix.max()) + 1, int(iy.max()) + 1
    flat = iy * nx + ix

    count = np.bincount(flat, minlength=nx * ny)
    s1 = np.bincount(flat, weights=z, minlength=nx * ny)
    s2 = np.bincount(flat, weights=z * z, minlength=nx * ny)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s1 / count
        var = s2 / count - mean**2
        std = np.sqrt(np.clip(var, 0, None)) * np.sqrt(count / np.maximum(count - 1, 1))
    mean[count == 0] = np.nan
    std[count < 2] = np.nan
    shape = (ny, nx)
    return Grid(x0, y0, cell, mean.reshape(shape), std.reshape(shape), count.reshape(shape))
