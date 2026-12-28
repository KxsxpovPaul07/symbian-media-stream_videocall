"""Frame-level timing metadata helpers (Python 3 + PyS60 compatible)."""

import struct

META_FMT = "!II"  # frame_id (uint32), pts_ms (uint32)
META_SIZE = struct.calcsize(META_FMT)


def wrap_frame(frame_id, pts_ms, payload):
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("payload must be bytes")
    header = struct.pack(META_FMT, int(frame_id) & 0xFFFFFFFF, int(pts_ms) & 0xFFFFFFFF)
    return header + bytes(payload)


def unwrap_frame(data):
    if len(data) < META_SIZE:
        raise ValueError("frame shorter than metadata header")
    frame_id, pts_ms = struct.unpack_from(META_FMT, data, 0)
    return frame_id, pts_ms, data[META_SIZE:]
