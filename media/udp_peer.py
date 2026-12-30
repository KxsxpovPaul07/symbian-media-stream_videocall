try:
    from .frame_meta import META_SIZE, unwrap_frame, wrap_frame
except ImportError:
    from frame_meta import META_SIZE, unwrap_frame, wrap_frame
import argparse
import socket
import time
from pathlib import Path

from udp_packet import (
    FLAG_EOF,
    FLAG_KEYFRAME,
    MAX_PAYLOAD,
    STREAM_VIDEO,
    pack_packet,
    unpack_packet,
)


def send_frame(
    sock: socket.socket,
    host: str,
    port: int,
    frame: bytes,
    seq_base: int = 0,
    stream_id: int = STREAM_VIDEO,
) -> int:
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


def recv_loop(
    bind_host: str,
    bind_port: int,
    timeout: float = 10.0,
    out_path: Path | None = None,
) -> None:
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind((bind_host, bind_port))
    rx.settimeout(timeout)

    buffers: dict[int, dict[int, bytes]] = {}
    frame_starts: dict[int, int] = {}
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
            try:
                stream_id, seq, flags, payload = unpack_packet(data)
            except ValueError as exc:
                print(f"[!] Bad packet from {addr}: {exc}")
                continue

            stream_chunks = buffers.setdefault(stream_id, {})
            if flags & FLAG_KEYFRAME:
                frame_starts[stream_id] = seq
                stream_chunks.clear()
            stream_chunks[seq] = payload
            if flags & FLAG_EOF:
                start_seq = frame_starts.get(stream_id, seq)
                ordered = sorted(
                    (packet_seq, packet_payload)
                    for packet_seq, packet_payload in stream_chunks.items()
                    if packet_seq >= start_seq
                )
                parts_cnt = len(ordered)
                frame = b"".join(packet_payload for _, packet_payload in ordered)
                stream_chunks.clear()
                frames += 1
                dt = time.monotonic() - started
                meta_tag = "raw"
                out_payload = frame
                if len(frame) >= META_SIZE:
                    try:
                        fid, pts_ms, payload_body = unwrap_frame(frame)
                        meta_tag = f"fid={fid},pts={pts_ms}ms"
                        out_payload = payload_body
                    except ValueError:
                        meta_tag = "raw"
                msg = (
                    f"[+] Frame #{frames} from {addr}: "
                    f"{len(out_payload)}B, stream={stream_id}, parts={parts_cnt}, "
                    f"{meta_tag}, t={dt:.2f}s"
                )
                if out_path is not None:
                    target = (
                        out_path
                        if frames == 1
                        else out_path.with_name(f"{out_path.stem}_{frames}{out_path.suffix}")
                    )
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(out_payload)
                    msg += f" -> saved {target}"
                print(msg)
    finally:
        rx.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="UDP media peer helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rx = sub.add_parser("recv")
    p_rx.add_argument("--host", default="0.0.0.0")
    p_rx.add_argument("--port", type=int, default=5005)
    p_rx.add_argument("--timeout", type=float, default=10.0)
    p_rx.add_argument("--out", type=Path, default=None)

    p_tx = sub.add_parser("send")
    p_tx.add_argument("--host", required=True)
    p_tx.add_argument("--port", type=int, default=5005)
    p_tx.add_argument("--file", type=Path, default=None)
    p_tx.add_argument("--size", type=int, default=4000)
    p_tx.add_argument("--count", type=int, default=3)
    p_tx.add_argument("--delay", type=float, default=0.05)

    args = parser.parse_args()
    if args.cmd == "recv":
        recv_loop(args.host, args.port, args.timeout, args.out)
    elif args.cmd == "send":
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        seq = 0
        try:
            if args.file is not None:
                payload = args.file.read_bytes()
                sent = send_frame(tx, args.host, args.port, payload, seq_base=seq)
                print(f"[>] Sent file {args.file} ({len(payload)}B, {sent} pkts)")
            else:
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
