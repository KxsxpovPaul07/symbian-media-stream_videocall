import struct

MAGIC = 0x53  # 'S'
VERSION = 0x01
FLAG_KEYFRAME = 1 << 0
FLAG_EOF = 1 << 1

STREAM_VIDEO = 1
STREAM_AUDIO = 2

# 14 bytes header: magic(B), version(B), flags(H), stream_id(I), seq(I), payload_len(H)
HEADER_STRUCT = struct.Struct("!BBHIIH")
HEADER_SIZE = HEADER_STRUCT.size
MAX_PAYLOAD = 1400


def pack_packet(stream_id: int, seq: int, payload: bytes, flags: int = 0) -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"payload too large: {len(payload)} > {MAX_PAYLOAD}")
    header = HEADER_STRUCT.pack(MAGIC, VERSION, flags, stream_id, seq, len(payload))
    return header + payload


def unpack_packet(data: bytes) -> tuple[int, int, int, bytes]:
    if len(data) < HEADER_SIZE:
        raise ValueError("packet shorter than header")
    magic, version, flags, stream_id, seq, payload_len = HEADER_STRUCT.unpack_from(data, 0)
    if magic != MAGIC or version != VERSION:
        raise ValueError(f"bad header magic/version: {magic:#x}/{version:#x}")
    end = HEADER_SIZE + payload_len
    if len(data) < end:
        raise ValueError("truncated payload")
    return stream_id, seq, flags, data[HEADER_SIZE:end]


if __name__ == "__main__":
    raw = pack_packet(STREAM_VIDEO, 42, b"\xff\xd8\xff\xd9", flags=FLAG_KEYFRAME | FLAG_EOF)
    sid, seq, flags, payload = unpack_packet(raw)
    assert (sid, seq, flags, payload) == (STREAM_VIDEO, 42, FLAG_KEYFRAME | FLAG_EOF, b"\xff\xd8\xff\xd9")
    print(f"[+] OK: header={HEADER_SIZE}B, total={len(raw)}B, stream={sid}, seq={seq}, flags={flags}")
