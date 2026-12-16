"""PDF survey QC report, laid out like a contractor's QC deliverable.

    1  Cover: survey metadata, overall verdict, overview figure
    2  QC summary: one row per test with status, criterion and result
    3  Survey lines
    4  Sensors and installation: lever arms, SVP, attitude
    5  Soundings and surface: curvature, fliers, density, uncertainty vs. TVU, holidays
    6  Notes, limitations and data citation

Built with reportlab (pure Python, no system libraries needed).
"""
from __future__ import annotations

import datetime as dt
import json
import tempfile
from pathlib import Path

import numpy as np
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .. import __version__
from ..qc.result import FAIL, INFO, PASS, WARN
from . import figures

STATUS_COLOUR = {PASS: colors.HexColor("#2e7d32"), WARN: colors.HexColor("#ef8f00"),
                 FAIL: colors.HexColor("#c62828"), INFO: colors.HexColor("#546e7a")}
NAVY = colors.HexColor("#1f3a5f")
GRID = colors.HexColor("#c9d1dc")
PAGE_W, PAGE_H = A4
MARGIN = 16 * mm
CONTENT_W = PAGE_W - 2 * MARGIN

_ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=_ss["Heading1"], fontSize=16, textColor=NAVY, spaceBefore=12, spaceAfter=6)
H2 = ParagraphStyle("H2", parent=_ss["Heading2"], fontSize=12.5, textColor=NAVY, spaceBefore=10, spaceAfter=4)
BODY = ParagraphStyle("Body", parent=_ss["BodyText"], fontSize=9, leading=12)
SMALL = ParagraphStyle("Small", parent=BODY, fontSize=7.5, leading=9.5)
CAPTION = ParagraphStyle("Caption", parent=SMALL, textColor=colors.HexColor("#555555"), spaceAfter=8)
CELL = ParagraphStyle("Cell", parent=BODY, fontSize=7.5, leading=9)
TITLE = ParagraphStyle("Title", parent=_ss["Title"], fontSize=22, textColor=NAVY, alignment=TA_CENTER)


def _iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _table(rows, widths, header=True, zebra=True, extra=None) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.5),
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5)]
    if zebra:
        for i in range(1 if header else 0, len(rows)):
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f3f6fa")))
    t.setStyle(TableStyle(style + (extra or [])))
    return t


def _img(path: Path, width: float = CONTENT_W, max_height: float = 0.55 * PAGE_H) -> Image:
    from reportlab.lib.utils import ImageReader

    w, h = ImageReader(str(path)).getSize()
    if width * h / w > max_height:
        width = max_height * w / h
    return Image(str(path), width=width, height=width * h / w)


def _p(text, style=CELL) -> Paragraph:
    return Paragraph(str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), style)


def _status_cell(status: str) -> Paragraph:
    c = STATUS_COLOUR.get(status, colors.black).hexval()[2:]
    return Paragraph(f'<font color="#{c}"><b>{status}</b></font>', CELL)


def load_cruise_metadata(start: Path) -> dict:
    """Find the NOAA/DCDB cruise metadata JSON above a data directory, if present."""
    for parent in [start, *start.parents][:6]:
        for f in parent.glob("metadata/level_00/*MB-BATHY*metadata.json"):
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
    return {}


def _verdict(results) -> tuple[str, colors.Color]:
    n = {s: sum(r.status == s for r in results) for s in (PASS, WARN, FAIL)}
    if n[FAIL]:
        return (f"NOT ACCEPTED without action: {n[FAIL]} FAIL, {n[WARN]} WARN, {n[PASS]} PASS",
                STATUS_COLOUR[FAIL])
    if n[WARN]:
        return f"ACCEPTED WITH REMARKS: {n[WARN]} WARN, {n[PASS]} PASS", STATUS_COLOUR[WARN]
    return f"ACCEPTED: all {n[PASS]} tests passed", STATUS_COLOUR[PASS]


def build_report(run, path: Path, meta: dict | None = None, notes: list[str] | None = None) -> Path:
    meta = meta or {}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    res = {r.id: r for r in run.results}
    files = run.files
    t0 = min(f.pings["time"][0] for f in files)
    t1 = max(f.pings["time"][-1] for f in files)
    lat = np.concatenate([f.position["lat"] for f in files])
    lon = np.concatenate([f.position["lon"] for f in files])
    ship = meta.get("ship", "unknown vessel")
    cruise = meta.get("cruise_id", "")
    sonar = f"Kongsberg EM{files[0].model}"
    title = f"{ship} · {sonar} · {cruise}".strip(" ·")

    with tempfile.TemporaryDirectory() as tmp:
        figs = figures.all_figures(run, Path(tmp), title=None)
        story = []

        # ---- 1 cover --------------------------------------------------------------------------
        story += [Spacer(1, 6 * mm), Paragraph("Multibeam Survey QC Report", TITLE),
                  Paragraph(title, ParagraphStyle("sub", parent=BODY, alignment=TA_CENTER, fontSize=11,
                                                  textColor=colors.HexColor("#444444"))),
                  Spacer(1, 6 * mm)]
        info = [
            ["Vessel", ship, "Sonar", sonar],
            ["Cruise", cruise or "-", "Lines", f"{len(files)} ({files[0].path.name[:4]}–{files[-1].path.name[:4]})"],
            ["Period", f"{_iso(t0)} – {_iso(t1)}", "Duration", f"{(t1 - t0) / 3600:.1f} h"],
            ["Area (WGS 84)", f"{lat.min():.4f}–{lat.max():.4f} N, {lon.min():.4f}–{lon.max():.4f} E", "CRS",
             run.soundings.crs.name],
            ["Standard", f"IHO S-44 ed. 6.1, {run.order.name}", "Grid", f"{run.grid.cell:g} m nodes"],
            ["Soundings", f"{len(run.soundings):,} valid".replace(",", " "), "Generated",
             f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC, mbes-qc-toolkit {__version__}"],
        ]
        w = CONTENT_W
        story.append(_table([[_p(c, CELL) for c in row] for row in info], [0.15 * w, 0.38 * w, 0.12 * w, 0.35 * w],
                            header=False, zebra=False,
                            extra=[("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef2f7")),
                                   ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eef2f7"))]))
        story.append(Spacer(1, 5 * mm))
        verdict, vcol = _verdict(run.results)
        vt = Table([[Paragraph(f'<font color="white"><b>{verdict}</b></font>',
                               ParagraphStyle("v", parent=BODY, fontSize=11, alignment=TA_CENTER))]],
                   colWidths=[CONTENT_W])
        vt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), vcol), ("TOPPADDING", (0, 0), (-1, -1), 6),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        story += [vt, Spacer(1, 5 * mm), _img(figs["overview"]),
                  Paragraph("Figure 1. All valid soundings gridded and shown as a hillshade (vertical exaggeration ×6) "
                            "in the along-track frame. Fliers are kept in this view and show as dark pits.", CAPTION),
                  PageBreak()]

        # ---- 2 QC summary ---------------------------------------------------------------------
        story.append(Paragraph("1  QC summary", H1))
        rows = [["ID", "Test", "Status", "Criterion", "Result"]]
        for r in run.results:
            rows.append([_p(r.id), _p(r.name), _status_cell(r.status), _p(r.limit), _p(r.summary)])
        story.append(_table(rows, [0.05 * w, 0.19 * w, 0.085 * w, 0.245 * w, 0.43 * w]))
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph(
            "PASS: criterion met. WARN: criterion not met, but the data is usable for the stated order after the "
            "action described. FAIL: criterion not met; action required before delivery. Test IDs refer to the "
            "catalogue in docs/qc-tests.md.", SMALL))
        if notes:
            story.append(Paragraph("Surveyor's remarks", H2))
            for n in notes:
                story.append(Paragraph("• " + n, BODY))

        # ---- 3 lines ---------------------------------------------------------------------------
        story.append(Paragraph("2  Survey lines", H1))
        rows = [["File", "Start (UTC)", "End (UTC)", "Pings", "Valid beams", "Depth (m)", "Datagrams", "CRC"]]
        for f in files:
            v = f.soundings["valid"]
            d = f.soundings["z"] + np.repeat(f.pings["tx_depth"], f.pings["n_beams"])
            rows.append([_p(f.path.name), _p(_iso(f.pings["time"][0])[:16]), _p(_iso(f.pings["time"][-1])[11:16]),
                         f"{f.n_pings}", f"{100 * v.mean():.2f} %", f"{d[v].min():.0f}–{d[v].max():.0f}",
                         f"{f.integrity.total}", "OK" if f.integrity.ok else "ERROR"])
        story.append(_table(rows, [0.36 * w, 0.14 * w, 0.08 * w, 0.07 * w, 0.1 * w, 0.1 * w, 0.09 * w, 0.06 * w]))
        gaps = res["A2"].details.get("gaps", [])
        if gaps:
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph("Logging gaps: " + "; ".join(f"{g['start']} UTC ({g['seconds']:.0f} s)" for g in gaps),
                                   SMALL))

        # ---- 4 sensors -------------------------------------------------------------------------
        story += [PageBreak(), Paragraph("3  Sensors and installation", H1)]
        ins = files[0].installation
        rows = [["Sensor", "X fwd (m)", "Y stbd (m)", "Z down (m)", "Roll (°)", "Pitch (°)", "Heading (°)"]]
        for name, pre in (("TX transducer", "S1"), ("RX transducer", "S2"), ("Attitude sensor 1", "MS"),
                          ("Position system 1", "P1")):
            rows.append([name] + [ins.get(pre + c, "-") for c in "XYZRPH"])
        story.append(_table(rows, [0.25 * w] + [0.125 * w] * 6))
        story.append(Paragraph(f"Installation parameters from the first file (test A4: {res['A4'].summary}). "
                               f"Acquisition software: {ins.get('OSV', '-')}.", CAPTION))
        story += [KeepTogether([Paragraph("Sound velocity", H2), _img(figs["svp"]),
                                Paragraph(f"Figure 2. Left: the sound speed profile stored in the raw files. Right: "
                                          f"sound speed measured at the transducer vs. the profile at transducer "
                                          f"depth. C1: {res['C1'].summary}. C2: {res['C2'].summary}.", CAPTION)])]
        story += [KeepTogether([Paragraph("Motion", H2), _img(figs["attitude"]),
                                Paragraph(f"Figure 3. Roll, pitch and heave (every 10th sample). A3: "
                                          f"{res['A3'].summary}.", CAPTION)])]

        # ---- 5 soundings -----------------------------------------------------------------------
        story += [PageBreak(), Paragraph("4  Soundings and surface", H1)]
        half = 0.49 * w
        pair = Table([[_img(figs["curvature"], half), _img(figs["density"], half)]], colWidths=[0.5 * w, 0.5 * w])
        pair.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story += [pair, Paragraph(f"Figure 4. Left: stacked swath curvature (C3: {res['C3'].summary}). "
                                  f"Right: soundings per node after flier removal (E2: {res['E2'].summary}).", CAPTION)]
        story += [KeepTogether([Paragraph("Fliers", H2), _img(figs["fliers"]),
                                Paragraph(f"Figure 5. D4: {res['D4'].summary}. Fliers are excluded from the grid "
                                          "used by tests E2–E5.", CAPTION)])]
        worst = res["D4"].details.get("worst", [])[:10]
        if worst:
            rows = [["Easting (m)", "Northing (m)", "Depth (m)", "Residual (m)", "Beam", "Angle (°)"]]
            rows += [[f"{x['easting']:.1f}", f"{x['northing']:.1f}", f"{x['depth']:.1f}", f"{x['residual']:+.1f}",
                      f"{x['beam']}", f"{x['angle']:+.1f}"] for x in worst]
            story.append(KeepTogether([Paragraph("Largest fliers", H2), _table(rows, [w / 6] * 6)]))
        story += [PageBreak(), KeepTogether([Paragraph("Uncertainty against S-44", H2), _img(figs["uncertainty"]),
                                             Paragraph(f"Figure 6. Node 95 % uncertainty (1.96σ) as a fraction of the "
                                                       f"{run.order.name} TVU. E5: {res['E5'].summary}. "
                                                       f"D2: {res['D2'].summary}.", CAPTION)])]
        hol = res["E3"].details.get("holidays", [])
        story.append(Paragraph("Holidays", H2))
        story.append(Paragraph(f"E3: {res['E3'].summary}.", BODY))
        if hol:
            rows = [["Easting (m)", "Northing (m)", "Size (nodes)", "Area (m²)"]]
            rows += [[f"{h['easting']:.1f}", f"{h['northing']:.1f}", f"{h['nodes']}",
                      f"{h['nodes'] * run.grid.cell ** 2:.0f}"] for h in hol[:20]]
            story.append(_table(rows, [w / 4] * 4))

        # ---- 6 notes ---------------------------------------------------------------------------
        story.append(Paragraph("5  Method notes and limitations", H1))
        for t in (
            ("Soundings are taken from Kongsberg XYZ88 datagrams, which are already corrected in real time for "
            "attitude, installation offsets and refraction. Positions are interpolated to ping time and "
            "projected to UTM; the vessel frame is rotated by heading."),
            ("No tide or dynamic draft correction is applied. At these depths both are orders of magnitude "
            "below the TVU; on a shelf survey they must be applied before QC."),
            ("Node statistics use the median and 1.4826 × MAD so fliers do not bias the reference surface. "
            "D2 and E5 measure internal consistency, not absolute accuracy; absolute accuracy needs an "
            "independent reference (crosslines or a reference surface, tests F1–F3)."),
            ("Swath curvature (C3) is estimated by detrending every ping with its own across-track line and "
            "stacking residuals by beam angle. A roll bias cannot be separated from seabed cross-slope "
            "without reciprocal lines (patch test, F4)."),
        ):
            story.append(Paragraph("• " + t, BODY))
        story.append(Paragraph("Data source", H2))
        story.append(Paragraph(
            f"{ship}, cruise {cruise}, raw Kongsberg .all files. Archived by NOAA NCEI / IHO DCDB and "
            "distributed through AWS Open Data (s3://noaa-dcdb-bathymetry-pds), licence CC0 1.0. "
            "Not to be used for navigation.", BODY))

        def _page(canvas, doc):
            canvas.saveState()
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(colors.HexColor("#777777"))
            canvas.drawString(MARGIN, 9 * mm, f"Multibeam survey QC report · {title}")
            canvas.drawRightString(PAGE_W - MARGIN, 9 * mm, f"Page {doc.page}")
            canvas.setStrokeColor(NAVY)
            canvas.setLineWidth(0.6)
            canvas.line(MARGIN, PAGE_H - 11 * mm, PAGE_W - MARGIN, PAGE_H - 11 * mm)
            canvas.restoreState()

        doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
                                topMargin=15 * mm, bottomMargin=15 * mm, title="Multibeam Survey QC Report",
                                author="mbes-qc-toolkit")
        doc.build(story, onFirstPage=_page, onLaterPages=_page)
    return path
