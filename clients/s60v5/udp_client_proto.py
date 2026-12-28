# -*- coding: utf-8 -*-
"""Minimal S60v5-compatible framing helpers for the 14-byte UDP header."""

import socket
import struct

MAGIC = 0x53
VERSION = 0x01
FLAG_KEYFRAME = 1 << 0
FLAG_EOF = 1 << 1
STREAM_VIDEO = 1
STREAM_AUDIO = 2

HEADER_FMT = "!BBHIIH"
HEADER_SIZE = struct.calcsize(HEADER_FMT)
MAX_PAYLOAD = 1400


def pack_packet(stream_id, seq, payload, flags=0):
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload too large")
    header = struct.pack(
        HEADER_FMT,
        MAGIC,
        VERSION,
        flags,
        stream_id,
        seq,
        len(payload),
    )
    return header + payload


def unpack_packet(data):
    if len(data) < HEADER_SIZE:
        raise ValueError("packet shorter than header")
    magic, version, flags, stream_id, seq, payload_len = struct.unpack_from(
        HEADER_FMT, data, 0
    )
    if magic != MAGIC or version != VERSION:
        raise ValueError("bad magic/version")
    end = HEADER_SIZE + payload_len
    if len(data) < end:
        raise ValueError("truncated payload")
    return stream_id, seq, flags, data[HEADER_SIZE:end]


def send_udp_frame(host, port, frame_bytes, stream_id=STREAM_VIDEO, seq_base=0):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        chunks = [
            frame_bytes[i : i + MAX_PAYLOAD]
            for i in range(0, len(frame_bytes), MAX_PAYLOAD)
        ] or [b""]
        for idx, part in enumerate(chunks):
            flags = 0
            if idx == 0:
                flags |= FLAG_KEYFRAME
            if idx == len(chunks) - 1:
                flags |= FLAG_EOF
            pkt = pack_packet(stream_id, seq_base + idx, part, flags=flags)
            sock.sendto(pkt, (host, port))
        return len(chunks)
    finally:
        sock.close()
