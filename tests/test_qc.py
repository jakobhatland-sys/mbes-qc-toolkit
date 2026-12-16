"""Unit tests for the QC tests, on small synthetic surveys with known answers."""
from __future__ import annotations

import numpy as np
import pytest
from pyproj import CRS

from mbes_qc.georef import Soundings
from mbes_qc.grid import bin_grid
from mbes_qc.qc import checks_grid as cg
from mbes_qc.qc import checks_soundings as cs
from mbes_qc.qc.result import FAIL, PASS, WARN
from mbes_qc.qc.s44 import get_order, thu, tvu
from mbes_qc.qc.stats import group_median, group_median_mad

ORDER2 = get_order("2")


# --- S-44 -----------------------------------------------------------------------------------
def test_tvu_values():
    # S-44 ed. 6 Table 1
    assert tvu(0, "special") == pytest.approx(0.25)
    assert tvu(40, "1a") == pytest.approx(np.hypot(0.5, 0.013 * 40))
    assert tvu(3000, "2") == pytest.approx(np.hypot(1.0, 69.0))
    assert thu(100, "2") == pytest.approx(30.0)
    assert thu(100, "exclusive") == pytest.approx(1.0)


def test_unknown_order():
    with pytest.raises(ValueError):
        get_order("3")


# --- robust statistics ------------------------------------------------------------------------
def test_group_median_even_and_odd():
    g = np.array([0, 0, 0, 1, 1, 1, 1])
    v = np.array([3.0, 1.0, 2.0, 10.0, 40.0, 20.0, 30.0])
    np.testing.assert_allclose(group_median(g, v), [2, 2, 2, 25, 25, 25, 25])


def test_group_mad_ignores_outlier():
    g = np.zeros(11, int)
    v = np.r_[np.arange(10.0), 1000.0]
    med, sigma, n = group_median_mad(g, v)
    assert med[0] == 5.0
    assert sigma[0] == pytest.approx(1.4826 * 3.0)
    assert n[0] == 11


# --- synthetic survey -------------------------------------------------------------------------
def synthetic_survey(n_pings=400, n_beams=101, depth=100.0, noise=0.05, smile=0.0, seed=1):
    """Flat seabed, straight line northwards, 1 m ping spacing, +-60 deg swath.
    `smile` adds a refraction-like error: depth error = smile * (angle / 60 deg)^2."""
    rng = np.random.default_rng(seed)
    ang = np.radians(np.linspace(-60, 60, n_beams))
    y = depth * np.tan(ang)
    ping = np.repeat(np.arange(n_pings), n_beams)
    beam = np.tile(np.arange(n_beams), n_pings)
    across = np.tile(y, n_pings)
    z = depth + smile * (np.tile(ang, n_pings) / np.radians(60)) ** 2 + rng.normal(0, noise, ping.size)
    return Soundings(easting=500000.0 + across, northing=6.7e6 + ping * 1.0, depth=z, beam=beam, ping=ping,
                     acrosstrack=across, valid=np.ones(ping.size, bool), crs=CRS.from_epsg(32632))


def test_flier_finder_finds_planted_spikes():
    s = synthetic_survey()
    planted = np.array([1000, 15000, 30000])
    s.depth[planted] += np.array([25.0, -30.0, 40.0])
    g = bin_grid(s.easting, s.northing, s.depth, 10.0)
    ns = cs.node_stats(s, g)
    res, mask = cs.d4_fliers(s, ns, ORDER2)
    assert set(np.flatnonzero(mask)) == set(planted)
    assert res.status == WARN
    assert res.details["worst"][0]["residual"] == pytest.approx(40.0, abs=0.5)


def test_clean_survey_has_no_fliers_and_passes_tvu():
    s = synthetic_survey()
    g = bin_grid(s.easting, s.northing, s.depth, 10.0)
    ns = cs.node_stats(s, g)
    res, mask = cs.d4_fliers(s, ns, ORDER2)
    assert res.status == PASS and not mask.any()
    assert cs.d2_tvu_consistency(s, ns, get_order("special")).status == PASS


def test_tvu_fails_when_noise_exceeds_order():
    s = synthetic_survey(noise=0.5)  # 95 % ~ 1 m, Special Order allows ~0.26 m at 100 m
    g = bin_grid(s.easting, s.northing, s.depth, 10.0)
    ns = cs.node_stats(s, g)
    assert cs.d2_tvu_consistency(s, ns, get_order("special")).status == FAIL


def test_refraction_smile_detected():
    s = synthetic_survey(smile=3.0)
    g = bin_grid(s.easting, s.northing, s.depth, 10.0)
    ns = cs.node_stats(s, g)
    res = cs.c3_beam_angle_bias(s, ns, get_order("1a"))
    assert res.status == FAIL
    # outer beams deeper than nadir by up to the planted 3 m (line fit absorbs part of it)
    assert np.nanmax(res.details["bias"]) > 1.5


def test_no_smile_on_flat_seabed():
    s = synthetic_survey(smile=0.0)
    g = bin_grid(s.easting, s.northing, s.depth, 10.0)
    ns = cs.node_stats(s, g)
    assert cs.c3_beam_angle_bias(s, ns, get_order("1a")).status == PASS


def test_ping_detrend_removes_cross_slope():
    s = synthetic_survey(noise=0.0)
    s.depth += 0.1 * s.acrosstrack  # 5.7 deg cross-slope
    r, slope = cs.ping_detrend(s, np.ones(len(s), bool))
    np.testing.assert_allclose(slope, 0.1, atol=1e-9)
    np.testing.assert_allclose(r, 0.0, atol=1e-6)


# --- grid tests -------------------------------------------------------------------------------
def test_holiday_detected_inside_but_not_at_edge():
    s = synthetic_survey()
    hole = (np.abs(s.acrosstrack) < 15) & (s.northing > 6.7e6 + 150) & (s.northing < 6.7e6 + 180)
    keep = ~hole
    g = bin_grid(s.easting[keep], s.northing[keep], s.depth[keep], 10.0)
    res = cg.e3_holidays(g, get_order("special"))
    assert res.value == 1 and res.status == FAIL      # 100 % coverage order -> FAIL
    assert cg.e3_holidays(g, ORDER2).status == WARN   # 5 % coverage order -> WARN
    g_full = bin_grid(s.easting, s.northing, s.depth, 10.0)
    assert cg.e3_holidays(g_full, ORDER2).status == PASS


def test_density_and_node_uncertainty():
    s = synthetic_survey()
    g = bin_grid(s.easting, s.northing, s.depth, 10.0)
    assert cg.e2_density(g).status == PASS
    assert cg.e5_node_uncertainty(g, get_order("special")).status == PASS
    sparse = bin_grid(s.easting[::40], s.northing[::40], s.depth[::40], 10.0)
    assert cg.e2_density(sparse).status == FAIL
