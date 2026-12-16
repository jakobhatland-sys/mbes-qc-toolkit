"""Tests for the .all reader.

Unit tests build synthetic datagrams byte by byte, so they run in CI without any survey data.
The integration test runs against the real Fugro Brasilis test line if it has been downloaded,
and checks the counts against MB-System's `mbinfo` output (.inf) published by NOAA for the same file.
"""
from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest

from mbes_qc.io.kongsberg_all import (
    XYZ88_BEAM,
    IntegrityReport,
    decode_installation,
    iter_datagrams,
    read_all,
    to_posix,
)

DATE = 20240523
MS = 22 * 3600_000 + 8 * 60_000  # 22:08:00.000


def frame(dtype: int, body: bytes, counter: int = 1, model: int = 302, serial: int = 103) -> bytes:
    """Wrap a body in a valid Kongsberg datagram frame (length, header, ETX, checksum)."""
    head = struct.pack("<BBHIIHH", 0x02, dtype, model, DATE, MS, counter, serial)
    payload = head[1:] + body  # bytes between STX and ETX
    checksum = sum(payload) & 0xFFFF
    dg = head + body + bytes([0x03]) + struct.pack("<H", checksum)
    return struct.pack("<I", len(dg)) + dg


def xyz88_body(z, y, x, detection=None) -> bytes:
    n = len(z)
    beams = np.zeros(n, dtype=XYZ88_BEAM)
    beams["z"], beams["y"], beams["x"] = z, y, x
    if detection is not None:
        beams["detection"] = detection
    head = struct.pack("<HHfHHfB3x", 12567, 15425, 2.3, n, n, 12345.6, 0)
    return head + beams.tobytes() + b"\x00"  # spare byte


def position_body(lat=27.1, lon=-87.75, nmea=b"$INGGA,220802.58") -> bytes:
    body = struct.pack("<iiHHHHBB", round(lat * 2e7), round(lon * 1e7), 60, 420, 12500, 12567, 0x81, len(nmea))
    body += nmea
    return body + (b"\x00" if len(body) % 2 else b"")


def attitude_body(rolls) -> bytes:
    body = struct.pack("<H", len(rolls))
    for k, r in enumerate(rolls):
        body += struct.pack("<HHhhhH", 10 * k, 0, round(r * 100), -50, 12, 12567)
    return body + b"\x00"


def test_to_posix():
    import datetime as dt
    expected = dt.datetime(2024, 5, 23, 22, 8, tzinfo=dt.timezone.utc).timestamp()
    assert to_posix(DATE, MS) == expected


def test_xyz88_roundtrip(tmp_path: Path):
    z = np.array([2800.0, 2810.5, 2820.25], dtype=np.float32)
    y = np.array([-1400.0, 0.0, 1450.0], dtype=np.float32)
    x = np.array([0.5, 0.0, -0.5], dtype=np.float32)
    det = np.array([0x00, 0x80, 0x00], dtype=np.uint8)  # middle beam invalid
    f = tmp_path / "synthetic.all"
    f.write_bytes(frame(0x58, xyz88_body(z, y, x, det), counter=7) + frame(0x58, xyz88_body(z, y, x), counter=8))

    a = read_all(f)
    assert a.integrity.ok
    assert a.model == 302
    assert a.n_pings == 2
    assert list(a.pings["counter"]) == [7, 8]
    assert a.pings["heading"][0] == pytest.approx(125.67)
    assert a.pings["sound_speed"][0] == pytest.approx(1542.5)
    np.testing.assert_allclose(a.soundings["z"], np.tile(z, 2))
    np.testing.assert_array_equal(a.soundings["valid"], [True, False, True, True, True, True])
    np.testing.assert_array_equal(a.soundings["ping"], [0, 0, 0, 1, 1, 1])
    np.testing.assert_array_equal(a.soundings["beam"], [0, 1, 2, 0, 1, 2])


def test_position_and_attitude(tmp_path: Path):
    f = tmp_path / "nav.all"
    f.write_bytes(frame(0x50, position_body()) + frame(0x41, attitude_body([0.1, -0.2, 0.3])))
    a = read_all(f)
    assert a.position["lat"][0] == pytest.approx(27.1)
    assert a.position["lon"][0] == pytest.approx(-87.75)
    assert a.position["sog"][0] == pytest.approx(4.2)
    assert a.position["input"][0].startswith("$INGGA")
    np.testing.assert_allclose(a.attitude["roll"], [0.1, -0.2, 0.3])
    np.testing.assert_allclose(np.diff(a.attitude["time"]), [0.01, 0.01], atol=1e-6)


def test_installation_parameters():
    text = b"WLZ=-2.345,S1X=17.566,S1Y=-0.555,S1Z=7.115,S1R=-0.546,OSV=SIS 4.3.2,\x00"
    p = decode_installation(memoryview(struct.pack("<HH", 334, 0) + text))
    assert p["S1X"] == "17.566"
    assert p["S1R"] == "-0.546"
    assert p["OSV"] == "SIS 4.3.2"
    assert p["_survey_line"] == "334"


def test_corrupt_checksum_is_counted():
    good = frame(0x58, xyz88_body([1.0], [0.0], [0.0]))
    bad = bytearray(good)
    bad[30] ^= 0xFF  # flip a body byte, checksum no longer matches
    rep = IntegrityReport()
    dgs = list(iter_datagrams(bytes(bad) + good, rep))
    assert len(dgs) == 2
    assert [d.checksum_ok for d in dgs] == [False, True]
    assert rep.bad_checksum == 1
    assert not rep.ok


def test_resync_after_garbage():
    good = frame(0x50, position_body())
    rep = IntegrityReport()
    dgs = list(iter_datagrams(b"\xde\xad\xbe\xef\x00" + good + good, rep))
    assert len(dgs) == 2
    assert rep.bad_stx > 0


def test_truncated_tail():
    good = frame(0x50, position_body())
    rep = IntegrityReport()
    dgs = list(iter_datagrams(good + good[:-10], rep))
    assert len(dgs) == 1
    assert rep.truncated_tail == len(good) - 10


# --- integration against real data -------------------------------------------------------------
REAL = (Path(__file__).resolve().parents[1] / "data" / "FBR20240522" / "multibeam" / "level_00"
        / "FBR20240522_RAW_EM302" / "0333_20240523_220801_FugroBrasilis.all")


@pytest.mark.skipif(not REAL.exists(), reason="run scripts/download_data.py --lines 0333 --products raw")
def test_real_line_matches_mbinfo():
    a = read_all(REAL)
    assert a.integrity.ok
    assert a.model == 302
    # Values from NOAA's MB-System .inf for this file
    assert a.n_pings == 104
    assert len(a.soundings["z"]) == 44928
    assert int(a.soundings["valid"].sum()) == 44498
    depth = a.soundings["z"] + np.repeat(a.pings["tx_depth"], a.pings["n_beams"])
    v = a.soundings["valid"]
    assert depth[v].min() == pytest.approx(2785.99, abs=0.05)
    assert depth[v].max() == pytest.approx(3001.92, abs=0.05)
    assert a.installation["S1X"] == "17.566"
