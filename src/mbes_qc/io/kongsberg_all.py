"""Reader for Kongsberg EM-series ``.all`` raw files.

Written from the Kongsberg datagram specification (EM datagram formats, doc. 850-160692),
without third-party sonar libraries.

Every datagram has the same frame::

    uint32  length          bytes that follow (STX .. checksum)
    uint8   STX = 0x02
    uint8   type            ASCII letter, e.g. 'X' = XYZ88
    uint16  EM model        e.g. 302
    uint32  date            YYYYMMDD
    uint32  time            ms since midnight (UTC)
    uint16  counter         ping counter or sequential counter
    uint16  serial number   system / sonar head serial
    ...     body
    uint8   ETX = 0x03
    uint16  checksum        sum of bytes between STX and ETX, mod 2**16

Decoded here:

    'X' XYZ88 depth         soundings in the vessel frame (z down, y starboard, x forward)
    'P' position            GNSS lat/lon, fix quality, speed, course, heading
    'A' attitude            roll, pitch, heave, heading samples per datagram
    'I' installation        ASCII key=value: lever arms, mounting angles, sensor setup
    'U' sound speed profile depth vs. sound speed used by the system

All other types are counted (for QC) but not decoded.
"""
from __future__ import annotations

import datetime as _dt
import struct
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

STX = 0x02
ETX = 0x03
HEADER = struct.Struct("<IBBHIIHH")  # length, STX, type, model, date, time, counter, serial
HEADER_SIZE = HEADER.size  # 20

DATAGRAM_NAMES = {
    0x30: "PU ID output",
    0x31: "PU status",
    0x33: "Extra parameters",
    0x41: "Attitude",
    0x43: "Clock",
    0x47: "Surface sound speed",
    0x48: "Heading",
    0x49: "Installation parameters (start)",
    0x4E: "Raw range and angle 78",
    0x4F: "Quality factor",
    0x50: "Position",
    0x52: "Runtime parameters",
    0x55: "Sound speed profile",
    0x58: "XYZ88 depth",
    0x59: "Seabed image 89",
    0x68: "Depth/height",
    0x69: "Installation parameters (stop)",
    0x6B: "Water column",
    0x6E: "Network attitude velocity",
    0x70: "Installation parameters (remote)",
}

# --- numpy record layouts ---------------------------------------------------------------------
XYZ88_BEAM = np.dtype([
    ("z", "<f4"),              # depth below transmit transducer, m (positive down)
    ("y", "<f4"),              # acrosstrack, m (positive starboard)
    ("x", "<f4"),              # alongtrack, m (positive forward)
    ("window", "<u2"),         # detection window length, samples
    ("quality", "u1"),         # quality factor (scaled std of range detection)
    ("incidence_adj", "i1"),   # beam incidence angle adjustment, 0.1 deg
    ("detection", "u1"),       # detection information; bit 7 set = invalid
    ("cleaning", "i1"),        # real-time cleaning information
    ("reflectivity", "<i2"),   # backscatter, 0.1 dB
])
assert XYZ88_BEAM.itemsize == 20

ATTITUDE_SAMPLE = np.dtype([
    ("dt_ms", "<u2"),          # time since datagram time, ms
    ("status", "<u2"),
    ("roll", "<i2"),           # 0.01 deg
    ("pitch", "<i2"),          # 0.01 deg
    ("heave", "<i2"),          # cm
    ("heading", "<u2"),        # 0.01 deg
])
assert ATTITUDE_SAMPLE.itemsize == 12


@dataclass
class Datagram:
    offset: int          # byte offset of the length field in the file
    type: int
    model: int
    time: float          # POSIX seconds, UTC
    counter: int
    serial: int
    body: memoryview     # bytes after the 20-byte header, up to (not incl.) ETX
    checksum_ok: bool


@dataclass
class IntegrityReport:
    """Datagram-level integrity statistics (QC test A1)."""
    file_size: int = 0
    bytes_parsed: int = 0
    counts: Counter = field(default_factory=Counter)
    bad_stx: int = 0
    bad_etx: int = 0
    bad_checksum: int = 0
    truncated_tail: int = 0      # bytes left over at end of file

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def ok(self) -> bool:
        return self.bad_stx == 0 and self.bad_etx == 0 and self.bad_checksum == 0 and self.truncated_tail == 0


_date_cache: dict[int, float] = {}


def to_posix(date: int, ms: int) -> float:
    """Kongsberg date (YYYYMMDD) + ms since midnight -> POSIX seconds UTC."""
    base = _date_cache.get(date)
    if base is None:
        if date == 0:
            base = 0.0
        else:
            d = _dt.datetime(date // 10000, (date // 100) % 100, date % 100, tzinfo=_dt.timezone.utc)
            base = d.timestamp()
        _date_cache[date] = base
    return base + ms / 1000.0


def iter_datagrams(data: bytes | memoryview, report: IntegrityReport | None = None,
                   verify_checksum: bool = True) -> Iterator[Datagram]:
    """Walk a .all byte buffer datagram by datagram.

    On a bad STX the reader scans forward byte by byte until it finds a plausible header again,
    so one corrupt datagram does not stop the whole file.
    """
    buf = memoryview(data)
    arr = np.frombuffer(buf, dtype=np.uint8)
    n = len(buf)
    if report is not None:
        report.file_size = n
    i = 0
    while i + HEADER_SIZE <= n:
        length, stx, dtype, model, date, ms, counter, serial = HEADER.unpack_from(buf, i)
        end = i + 4 + length  # one past the checksum
        if stx != STX or length < HEADER_SIZE or end > n:
            if end > n and stx == STX and report is not None:
                report.truncated_tail = n - i
                break
            if report is not None:
                report.bad_stx += 1
            i += 1
            continue
        etx = buf[end - 3]
        if etx != ETX:
            if report is not None:
                report.bad_etx += 1
            i += 1
            continue
        ok = True
        if verify_checksum:
            stored = buf[end - 2] | (buf[end - 1] << 8)
            ok = int(arr[i + 5:end - 3].sum(dtype=np.uint64)) & 0xFFFF == stored
            if not ok and report is not None:
                report.bad_checksum += 1
        if report is not None:
            report.counts[dtype] += 1
            report.bytes_parsed += end - i
        yield Datagram(i, dtype, model, to_posix(date, ms), counter, serial,
                       buf[i + HEADER_SIZE:end - 3], ok)
        i = end
    else:
        if report is not None and i < n:
            report.truncated_tail = n - i


# --- datagram decoders ------------------------------------------------------------------------
XYZ88_HEAD = struct.Struct("<HHfHHfB3x")  # heading, sound speed, tx depth, nbeams, nvalid, fs, scan


def decode_xyz88(body: memoryview) -> tuple[dict, np.ndarray]:
    heading, ss, tx_depth, nbeams, nvalid, fs, scan = XYZ88_HEAD.unpack_from(body, 0)
    beams = np.frombuffer(body, dtype=XYZ88_BEAM, count=nbeams, offset=XYZ88_HEAD.size)
    ping = {
        "heading": heading * 0.01,
        "sound_speed": ss * 0.1,
        "tx_depth": tx_depth,
        "n_beams": nbeams,
        "n_valid": nvalid,
        "sample_rate": fs,
        "scanning_info": scan,
    }
    return ping, beams


POSITION = struct.Struct("<iiHHHHBB")


def decode_position(body: memoryview) -> dict:
    lat, lon, fixq, sog, cog, hdg, descr, nin = POSITION.unpack_from(body, 0)
    raw = bytes(body[POSITION.size:POSITION.size + nin])
    return {
        "lat": lat / 20_000_000.0,
        "lon": lon / 10_000_000.0,
        "fix_quality_m": fixq / 100.0,
        "sog": sog / 100.0,              # m/s
        "cog": cog * 0.01,
        "heading": hdg * 0.01,
        "system": descr,
        "input": raw.decode("ascii", errors="replace").strip(),  # e.g. the original $GPGGA
    }


def decode_attitude(body: memoryview) -> np.ndarray:
    (n,) = struct.unpack_from("<H", body, 0)
    return np.frombuffer(body, dtype=ATTITUDE_SAMPLE, count=n, offset=2)


def decode_installation(body: memoryview) -> dict[str, str]:
    """Installation parameters: 2x uint16 then comma-separated ASCII 'KEY=value' pairs."""
    line, serial2 = struct.unpack_from("<HH", body, 0)
    text = bytes(body[4:]).split(b"\x00", 1)[0].decode("ascii", errors="replace")
    params = {"_survey_line": str(line), "_serial2": str(serial2)}
    for item in text.replace("\r", "").replace("\n", "").split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            params[k.strip()] = v.strip()
    return params


def decode_svp(body: memoryview) -> dict:
    date, ms, n, res = struct.unpack_from("<IIHH", body, 0)
    tab = np.frombuffer(body, dtype="<u4", count=2 * n, offset=12).reshape(n, 2)
    return {
        "time": to_posix(date, ms),
        "depth": tab[:, 0] * (res / 100.0),   # m
        "sound_speed": tab[:, 1] / 10.0,      # m/s
    }


# --- whole-file reader ------------------------------------------------------------------------
@dataclass
class AllFile:
    path: Path
    model: int
    integrity: IntegrityReport
    pings: dict[str, np.ndarray]           # one row per XYZ88 datagram (swath)
    soundings: dict[str, np.ndarray]       # one row per beam
    position: dict[str, np.ndarray]
    attitude: dict[str, np.ndarray]
    installation: dict[str, str]
    svp: list[dict]

    @property
    def n_pings(self) -> int:
        return len(self.pings["time"])


def _columns(rows: list[dict]) -> dict[str, np.ndarray]:
    if not rows:
        return {}
    return {k: np.array([r[k] for r in rows]) for k in rows[0]}


def read_all(path: str | Path, verify_checksum: bool = True) -> AllFile:
    """Read a .all file into column arrays."""
    path = Path(path)
    data = path.read_bytes()
    report = IntegrityReport()

    ping_rows: list[dict] = []
    beam_blocks: list[np.ndarray] = []
    pos_rows: list[dict] = []
    att_blocks: list[tuple[float, np.ndarray]] = []
    installation: dict[str, str] = {}
    svps: list[dict] = []
    model = 0

    for d in iter_datagrams(data, report, verify_checksum):
        model = model or d.model
        if d.type == 0x58:
            ping, beams = decode_xyz88(d.body)
            ping.update(time=d.time, counter=d.counter, serial=d.serial)
            ping_rows.append(ping)
            beam_blocks.append(beams)
        elif d.type == 0x50:
            p = decode_position(d.body)
            p["time"] = d.time
            pos_rows.append(p)
        elif d.type == 0x41:
            att_blocks.append((d.time, decode_attitude(d.body)))
        elif d.type == 0x49 and not installation:
            installation = decode_installation(d.body)
        elif d.type == 0x55:
            svps.append(decode_svp(d.body))

    pings = _columns(ping_rows)
    if beam_blocks:
        beams = np.concatenate(beam_blocks)
        counts = np.array([len(b) for b in beam_blocks])
        soundings = {name: beams[name] for name in XYZ88_BEAM.names}
        soundings["ping"] = np.repeat(np.arange(len(beam_blocks)), counts)
        soundings["beam"] = np.concatenate([np.arange(c) for c in counts])
        soundings["valid"] = (beams["detection"] & 0x80) == 0
    else:
        soundings = {}

    if att_blocks:
        t = np.concatenate([t0 + a["dt_ms"] / 1000.0 for t0, a in att_blocks])
        a = np.concatenate([a for _, a in att_blocks])
        attitude = {
            "time": t,
            "roll": a["roll"] * 0.01,
            "pitch": a["pitch"] * 0.01,
            "heave": a["heave"] * 0.01,
            "heading": a["heading"] * 0.01,
            "status": a["status"],
        }
    else:
        attitude = {}

    return AllFile(path, model, report, pings, soundings, _columns(pos_rows), attitude,
                   installation, svps)
