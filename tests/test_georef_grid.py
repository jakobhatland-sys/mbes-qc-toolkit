from __future__ import annotations

import numpy as np
import pytest

from mbes_qc.georef import rotate_to_map, unwrap_interp, utm_crs_for
from mbes_qc.grid import bin_grid


@pytest.mark.parametrize(
    "heading, x, y, de, dn",
    [
        (0.0, 1.0, 0.0, 0.0, 1.0),    # north-bound, forward = north
        (0.0, 0.0, 1.0, 1.0, 0.0),    # north-bound, starboard = east
        (90.0, 1.0, 0.0, 1.0, 0.0),   # east-bound, forward = east
        (90.0, 0.0, 1.0, 0.0, -1.0),  # east-bound, starboard = south
        (180.0, 0.0, 1.0, -1.0, 0.0), # south-bound, starboard = west
    ],
)
def test_rotate_to_map(heading, x, y, de, dn):
    e, n = rotate_to_map(np.array([x]), np.array([y]), np.array([heading]))
    assert e[0] == pytest.approx(de, abs=1e-12)
    assert n[0] == pytest.approx(dn, abs=1e-12)


def test_rotation_preserves_distance():
    rng = np.random.default_rng(0)
    x, y, h = rng.normal(size=100), rng.normal(size=100), rng.uniform(0, 360, 100)
    e, n = rotate_to_map(x, y, h)
    np.testing.assert_allclose(np.hypot(e, n), np.hypot(x, y))


def test_heading_interpolation_across_north():
    h = unwrap_interp(np.array([0.5]), np.array([0.0, 1.0]), np.array([350.0, 10.0]))
    assert h[0] == pytest.approx(0.0, abs=1e-9)


def test_utm_zone():
    assert utm_crs_for(-87.5, 27.0).to_epsg() == 32616
    assert utm_crs_for(5.3, 60.4).to_epsg() == 32632     # Bergen, Norway exception (32V)
    assert utm_crs_for(15.6, 78.2).to_epsg() == 32633    # Longyearbyen, Svalbard exception
    assert utm_crs_for(-40.0, -20.0).to_epsg() == 32724


def test_bin_grid_statistics():
    # four soundings in cell (0,0), one in cell (1,0), none in (0,1)
    e = np.array([1.0, 2.0, 3.0, 4.0, 15.0, 15.0])
    n = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 15.0])
    z = np.array([100.0, 102.0, 98.0, 100.0, 50.0, 70.0])
    g = bin_grid(e, n, z, cell=10.0)
    assert g.mean.shape == (2, 2)
    assert g.count[0, 0] == 4
    assert g.mean[0, 0] == pytest.approx(100.0)
    assert g.std[0, 0] == pytest.approx(np.std([100, 102, 98, 100], ddof=1))
    assert g.count[0, 1] == 1 and np.isnan(g.std[0, 1])
    assert np.isnan(g.mean[1, 0])
    assert g.mean[1, 1] == pytest.approx(70.0)
