"""QC tests on raw data and sensors (catalogue groups A and C).

Each function takes decoded AllFile objects and returns a QCResult.
"""
from __future__ import annotations

import datetime as dt

import numpy as np

from ..io.kongsberg_all import AllFile
from .result import FAIL, INFO, PASS, WARN, QCResult


def _iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def a1_integrity(files: list[AllFile]) -> QCResult:
    """A1: every datagram framed correctly and checksum-verified."""
    tot = sum(f.integrity.total for f in files)
    bad = {f.path.name: (f.integrity.bad_stx, f.integrity.bad_etx, f.integrity.bad_checksum,
                         f.integrity.truncated_tail) for f in files if not f.integrity.ok}
    status = PASS if not bad else FAIL
    return QCResult("A1", "Datagram integrity", status, tot, "0 corrupt datagrams",
                    f"{tot} datagrams in {len(files)} files, {len(bad)} files with errors",
                    {"files_with_errors": bad})


def a2_time_continuity(files: list[AllFile], gap_factor: float = 3.0) -> QCResult:
    """A2: ping times monotonic, no gaps longer than gap_factor x the nominal ping cycle,
    and no gap between consecutive files.

    In dual-swath mode the sonar fires two swaths ~0.2 s apart and then waits for the echo, so
    ping intervals alternate short/long. The nominal cycle is taken from the long intervals only.
    """
    files = sorted(files, key=lambda f: f.pings["time"][0])
    t = np.concatenate([f.pings["time"] for f in files])
    dt_ = np.diff(t)
    long_ = dt_[dt_ > 0.5 * np.percentile(dt_, 75)]
    nominal = float(np.median(long_))
    back = int(np.sum(dt_ <= 0))
    gaps = np.flatnonzero(dt_ > gap_factor * nominal)
    gap_list = [{"start": _iso(t[i]), "seconds": round(float(dt_[i]), 1)} for i in gaps[:20]]
    if back:
        status = FAIL
    elif len(gaps):
        status = WARN
    else:
        status = PASS
    return QCResult("A2", "Ping time continuity", status, len(gaps),
                    f"no backwards time, no gap > {gap_factor:g} x nominal ping interval",
                    f"nominal ping cycle {nominal:.2f} s, {len(gaps)} gaps, {back} non-increasing timestamps",
                    {"nominal_interval_s": nominal, "gaps": gap_list, "non_increasing": back})


def a3_sensor_rates(files: list[AllFile], min_attitude_hz: float = 50.0, min_position_hz: float = 0.9) -> QCResult:
    """A3: attitude and position update rates high enough for the ping rate."""
    def rate(t):
        return (len(t) - 1) / (t[-1] - t[0]) if len(t) > 1 else 0.0

    att = min(rate(f.attitude["time"]) for f in files)
    pos = min(rate(f.position["time"]) for f in files)
    ok = att >= min_attitude_hz and pos >= min_position_hz
    return QCResult("A3", "Sensor update rates", PASS if ok else FAIL, round(att, 1),
                    f"attitude >= {min_attitude_hz:g} Hz, position >= {min_position_hz:g} Hz",
                    f"attitude {att:.0f} Hz, position {pos:.2f} Hz (lowest over all files)",
                    {"attitude_hz": att, "position_hz": pos})


PER_FILE_KEYS = {"RFN"}  # raw file name changes with every file by design


def a4_installation_consistency(files: list[AllFile]) -> QCResult:
    """A4: installation parameters (lever arms, mounting angles) identical in every file."""
    keys = sorted({k for f in files for k in f.installation if not k.startswith("_") and k not in PER_FILE_KEYS})
    diffs = {k: sorted({f.installation.get(k, "") for f in files}) for k in keys}
    diffs = {k: v for k, v in diffs.items() if len(v) > 1}
    return QCResult("A4", "Installation parameters consistent", PASS if not diffs else FAIL, len(diffs),
                    "identical in all files",
                    f"{len(keys)} parameters compared across {len(files)} files, {len(diffs)} differ",
                    {"differences": diffs})


def a5_valid_beams(files: list[AllFile], min_fraction: float = 0.95) -> QCResult:
    """A5: share of beams the sonar marked as valid detections."""
    n = sum(len(f.soundings["valid"]) for f in files)
    v = sum(int(f.soundings["valid"].sum()) for f in files)
    frac = v / n
    return QCResult("A5", "Valid beam ratio", PASS if frac >= min_fraction else FAIL, round(100 * frac, 2),
                    f">= {100 * min_fraction:g} % valid",
                    f"{v} of {n} beams valid ({100 * frac:.2f} %)")


def c1_svp(files: list[AllFile], max_age_hours: float = 24.0) -> QCResult:
    """C1: sound speed profile age at survey start, and whether it reaches the survey depth."""
    svps = [s for f in files for s in f.svp]
    if not svps:
        return QCResult("C1", "SVP age and coverage", FAIL, None, "profile present", "no SVP datagram found")
    start = min(f.pings["time"][0] for f in files)
    newest = max(svps, key=lambda s: s["time"])
    age_h = (start - newest["time"]) / 3600.0
    max_depth = max(float(np.max(f.soundings["z"] + np.repeat(f.pings["tx_depth"], f.pings["n_beams"])))
                    for f in files)
    reaches = float(newest["depth"].max()) >= max_depth
    # SIS extends casts to full ocean depth: report the deepest gap between profile points as a hint
    gaps = np.diff(newest["depth"])
    deep_step = float(gaps.max()) if len(gaps) else 0.0
    if age_h > max_age_hours or not reaches:
        status = FAIL
    else:
        status = PASS
    return QCResult(
        "C1", "SVP age and coverage", status, round(age_h, 1),
        f"profile <= {max_age_hours:g} h old and reaching max survey depth",
        f"profile from {_iso(newest['time'])} UTC is {age_h / 24:.0f} days old at survey start; "
        f"reaches {newest['depth'].max():.0f} m vs. max survey depth {max_depth:.0f} m "
        f"(largest step between profile points {deep_step:.0f} m, likely extrapolated)",
        {"profile_time": _iso(newest["time"]), "age_hours": age_h, "profile_points": len(newest["depth"]),
         "profile_max_depth": float(newest["depth"].max()), "survey_max_depth": max_depth,
         "distinct_profiles": len({s["time"] for s in svps})},
    )


def c2_surface_sound_speed(files: list[AllFile], max_diff: float = 2.0, min_fraction: float = 0.95) -> QCResult:
    """C2: sound speed at the transducer (used for beam steering) vs. the profile at transducer depth."""
    diffs = []
    for f in files:
        svp = max(f.svp, key=lambda s: s["time"]) if f.svp else None
        if svp is None:
            continue
        prof = np.interp(f.pings["tx_depth"], svp["depth"], svp["sound_speed"])
        diffs.append(f.pings["sound_speed"] - prof)
    if not diffs:
        return QCResult("C2", "Surface sound speed vs. profile", INFO, None, "", "no SVP to compare with")
    d = np.concatenate(diffs)
    frac = float(np.mean(np.abs(d) <= max_diff))
    return QCResult("C2", "Surface sound speed vs. profile", PASS if frac >= min_fraction else FAIL,
                    round(float(np.median(d)), 2), f"|delta| <= {max_diff:g} m/s for >= {100 * min_fraction:g} % of pings",
                    f"median delta {np.median(d):+.2f} m/s, max |delta| {np.abs(d).max():.2f} m/s, "
                    f"{100 * frac:.1f} % of pings within {max_diff:g} m/s",
                    {"median": float(np.median(d)), "max_abs": float(np.abs(d).max())})
