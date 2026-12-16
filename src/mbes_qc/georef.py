"""Georeferencing: soundings from the vessel frame to projected coordinates.

XYZ88 already gives each sounding relative to the vessel, corrected in real time for
attitude, refraction (ray tracing through the SVP) and the installation offsets:

    x  alongtrack, positive forward
    y  acrosstrack, positive starboard
    z  depth below the transmit transducer, positive down

What remains is to place the vessel frame on the map:

    1. interpolate the position fixes to each ping time
    2. project lat/lon to UTM
    3. rotate (x, y) by the vessel heading at ping time
    4. add transmit transducer depth to get depth below the waterline

Tide and draft changes are ignored. That is acceptable for this ~3 km deep transit, where
they are orders of magnitude below the S-44 TVU, but it is listed as a known limitation.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pyproj import CRS, Transformer

from .io.kongsberg_all import AllFile


def utm_crs_for(lon: float, lat: float) -> CRS:
    """WGS 84 / UTM CRS for a point, including the Norway (32V) and Svalbard zone exceptions."""
    zone = int((lon + 180) // 6) + 1
    if 56 <= lat < 64 and 3 <= lon < 12:
        zone = 32
    elif 72 <= lat < 84 and lon >= 0:
        if lon < 9:
            zone = 31
        elif lon < 21:
            zone = 33
        elif lon < 33:
            zone = 35
        elif lon < 42:
            zone = 37
    return CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)


def rotate_to_map(x: np.ndarray, y: np.ndarray, heading_deg: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vessel frame (x forward, y starboard) -> map offsets (dE, dN).

    Heading is clockwise from grid north. For heading 0 the vessel points north, so
    forward = north and starboard = east; for heading 90 forward = east and starboard = south.
    """
    h = np.radians(heading_deg)
    s, c = np.sin(h), np.cos(h)
    de = x * s + y * c
    dn = x * c - y * s
    return de, dn


def unwrap_interp(t: np.ndarray, tp: np.ndarray, angle_deg: np.ndarray) -> np.ndarray:
    """Interpolate an angle in degrees without jumping across 0/360."""
    un = np.degrees(np.unwrap(np.radians(angle_deg)))
    return np.interp(t, tp, un) % 360.0


@dataclass
class Soundings:
    easting: np.ndarray
    northing: np.ndarray
    depth: np.ndarray       # m below waterline, positive down
    beam: np.ndarray
    ping: np.ndarray
    acrosstrack: np.ndarray
    valid: np.ndarray
    crs: CRS

    def __len__(self) -> int:
        return len(self.depth)


def georeference(f: AllFile, crs: CRS | None = None, valid_only: bool = True) -> Soundings:
    p, s, pos = f.pings, f.soundings, f.position
    t_ping = p["time"]

    lat = np.interp(t_ping, pos["time"], pos["lat"])
    lon = np.interp(t_ping, pos["time"], pos["lon"])
    if crs is None:
        crs = utm_crs_for(float(np.median(lon)), float(np.median(lat)))
    e0, n0 = Transformer.from_crs(4326, crs, always_xy=True).transform(lon, lat)

    idx = s["ping"]
    de, dn = rotate_to_map(s["x"].astype(float), s["y"].astype(float), p["heading"][idx])
    depth = s["z"].astype(float) + p["tx_depth"][idx]

    m = s["valid"] if valid_only else np.ones(len(idx), bool)
    return Soundings(
        easting=(np.asarray(e0)[idx] + de)[m],
        northing=(np.asarray(n0)[idx] + dn)[m],
        depth=depth[m],
        beam=s["beam"][m],
        ping=idx[m],
        acrosstrack=s["y"][m].astype(float),
        valid=s["valid"][m],
        crs=crs,
    )


def concat(parts: list[Soundings]) -> Soundings:
    """Join soundings from several lines (ping index is made unique across lines)."""
    offset, pings = 0, []
    for q in parts:
        pings.append(q.ping + offset)
        offset += int(q.ping.max()) + 1 if len(q) else 0
    cat = lambda name: np.concatenate([getattr(q, name) for q in parts])
    return Soundings(cat("easting"), cat("northing"), cat("depth"), cat("beam"), np.concatenate(pings),
                     cat("acrosstrack"), cat("valid"), parts[0].crs)
