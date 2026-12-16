"""Run the whole QC chain on a set of .all files.

    read -> georeference -> grid -> node statistics -> fliers -> cleaned grid -> tests -> JSON
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import __version__
from ..georef import Soundings, concat, georeference
from ..grid import Grid, bin_grid
from ..io.kongsberg_all import AllFile, read_all
from . import checks_grid as cg
from . import checks_raw as cr
from . import checks_soundings as cs
from .result import QCResult
from .s44 import Order, get_order


@dataclass
class QCRun:
    files: list[AllFile]
    order: Order
    soundings: Soundings
    grid: Grid              # grid of cleaned soundings (fliers removed)
    fliers: np.ndarray      # mask over soundings
    node: cs.NodeStats
    results: list[QCResult]

    def to_json(self) -> dict:
        return {
            "tool": f"mbes-qc-toolkit {__version__}",
            "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "files": [f.path.name for f in self.files],
            "s44_order": self.order.name,
            "grid_cell_m": self.grid.cell,
            "crs": self.soundings.crs.to_string(),
            "soundings": len(self.soundings),
            "results": [r.to_dict() for r in self.results],
        }


def run_qc(paths: list[Path], order: str = "2", cell: float = 50.0, svp_max_age_hours: float = 24.0,
           log=print) -> QCRun:
    o = get_order(order)
    files: list[AllFile] = []
    parts: list[Soundings] = []
    for p in sorted(paths):
        log(f"reading {p.name}")
        f = read_all(p)
        files.append(f)
        parts.append(georeference(f, crs=parts[0].crs if parts else None))
    s = concat(parts)

    log(f"gridding {len(s)} soundings at {cell:g} m")
    g0 = bin_grid(s.easting, s.northing, s.depth, cell)
    ns = cs.node_stats(s, g0)
    d4, flier = cs.d4_fliers(s, ns, o)
    keep = ~flier
    g = bin_grid(s.easting[keep], s.northing[keep], s.depth[keep], cell)

    log("running QC tests")
    results = [
        cr.a1_integrity(files),
        cr.a2_time_continuity(files),
        cr.a3_sensor_rates(files),
        cr.a4_installation_consistency(files),
        cr.a5_valid_beams(files),
        cr.c1_svp(files, svp_max_age_hours),
        cr.c2_surface_sound_speed(files),
        cs.c3_beam_angle_bias(s, ns, o, exclude=flier),
        cs.d2_tvu_consistency(s, ns, o),
        d4,
        cs.d5_beam_noise(s, ns, exclude=flier),
        cg.e2_density(g),
        cg.e3_holidays(g, o),
        cg.e5_node_uncertainty(g, o),
    ]
    return QCRun(files, o, s, g, flier, ns, results)


def write_json(run: QCRun, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run.to_json(), indent=2), encoding="utf-8")


def format_table(results: list[QCResult]) -> str:
    lines = [f"{'ID':4} {'Test':40} {'Status':6}  Summary", "-" * 110]
    for r in results:
        lines.append(f"{r.id:4} {r.name[:40]:40} {r.status:6}  {r.summary}")
    return "\n".join(lines)
