import socket
import threading

from udp_packet import (
    FLAG_EOF,
    FLAG_KEYFRAME,
    MAX_PAYLOAD,
    STREAM_VIDEO,
    pack_packet,
    unpack_packet,
)

HOST = "127.0.0.1"
PORT = 5005


def receiver(sock: socket.socket, out: list[bytes]) -> None:
    chunks: dict[int, bytes] = {}
    while True:
        data, _ = sock.recvfrom(4096)
        stream_id, seq, flags, payload = unpack_packet(data)
        if stream_id != STREAM_VIDEO:
            continue
        chunks[seq] = payload
        if flags & FLAG_EOF:
            break
    for seq in sorted(chunks):
        out.append(chunks[seq])


def main() -> None:
    frame = bytes((i % 251 for i in range(4000)))

    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind((HOST, PORT))
    rx.settimeout(3.0)

    received_chunks: list[bytes] = []
    t = threading.Thread(target=receiver, args=(rx, received_chunks), daemon=True)
    t.start()

    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    parts = [frame[i : i + MAX_PAYLOAD] for i in range(0, len(frame), MAX_PAYLOAD)]

    for seq, part in enumerate(parts):
        flags = 0
        if seq == 0:
            flags |= FLAG_KEYFRAME
        if seq == len(parts) - 1:
            flags |= FLAG_EOF
        pkt = pack_packet(STREAM_VIDEO, seq, part, flags=flags)
        tx.sendto(pkt, (HOST, PORT))

    t.join(timeout=3.0)
    tx.close()
    rx.close()

    rebuilt = b"".join(received_chunks)
    assert rebuilt == frame, f"mismatch: {len(rebuilt)} != {len(frame)}"
    print(f"[+] OK: sent {len(parts)} packets, rebuilt {len(rebuilt)} bytes")


if __name__ == "__main__":
    main()
