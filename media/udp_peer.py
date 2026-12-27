import argparse
import socket
import time

from udp_packet import (
    FLAG_EOF,
    FLAG_KEYFRAME,
    MAX_PAYLOAD,
    STREAM_VIDEO,
    pack_packet,
    unpack_packet,
)


def send_frame(sock: socket.socket, host: str, port: int, frame: bytes, seq_base: int = 0, stream_id: int = STREAM_VIDEO) -> int:
    parts = [frame[i : i + MAX_PAYLOAD] for i in range(0, len(frame), MAX_PAYLOAD)] or [b""]
    for idx, part in enumerate(parts):
        flags = 0
        if idx == 0:
            flags |= FLAG_KEYFRAME
        if idx == len(parts) - 1:
            flags |= FLAG_EOF
        pkt = pack_packet(stream_id, seq_base + idx, part, flags=flags)
        sock.sendto(pkt, (host, port))
    return len(parts)


def recv_loop(bind_host: str, bind_port: int, timeout: float = 10.0) -> None:
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind((bind_host, bind_port))
    rx.settimeout(timeout)

    chunks: dict[int, bytes] = {}
    frames = 0
    started = time.monotonic()

    print(f"[+] Listening UDP on {bind_host}:{bind_port}")
    try:
        while True:
            try:
                data, addr = rx.recvfrom(4096)
            except socket.timeout:
                print("[.] Timeout, stopping receiver")
                break
            stream_id, seq, flags, payload = unpack_packet(data)
            chunks[seq] = payload
            if flags & FLAG_EOF:
                frame = b"".join(chunks[k] for k in sorted(chunks))
                frames += 1
                dt = time.monotonic() - started
                print(f"[+] Frame #{frames} from {addr}: {len(frame)}B, parts={len(chunks)}, t={dt:.2f}s")
                chunks.clear()
    finally:
        rx.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="UDP media peer helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rx = sub.add_parser("recv")
    p_rx.add_argument("--host", default="0.0.0.0")
    p_rx.add_argument("--port", type=int, default=5005)
    p_rx.add_argument("--timeout", type=float, default=10.0)

    p_tx = sub.add_parser("send")
    p_tx.add_argument("--host", required=True)
    p_tx.add_argument("--port", type=int, default=5005)
    p_tx.add_argument("--size", type=int, default=4000)
    p_tx.add_argument("--count", type=int, default=3)
    p_tx.add_argument("--delay", type=float, default=0.05)

    args = parser.parse_args()
    if args.cmd == "recv":
        recv_loop(args.host, args.port, args.timeout)
    elif args.cmd == "send":
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        seq = 0
        try:
            for i in range(args.count):
                frame = bytes(((i + k) % 251 for k in range(args.size)))
                sent = send_frame(tx, args.host, args.port, frame, seq_base=seq)
                seq += sent
                print(f"[>] Sent frame {i + 1}/{args.count} ({len(frame)}B, {sent} pkts)")
                time.sleep(args.delay)
        finally:
            tx.close()


if __name__ == "__main__":
    main()
