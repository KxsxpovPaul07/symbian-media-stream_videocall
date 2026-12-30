import argparse
import asyncio
import json
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "media"))

from udp_packet import FLAG_EOF, FLAG_KEYFRAME, unpack_packet  # noqa: E402
from udp_peer import send_frame  # noqa: E402
try:
    from media.frame_meta import unwrap_frame, wrap_frame
except ImportError:
    from frame_meta import unwrap_frame, wrap_frame



def udp_receiver_thread(bind_host: str, bind_port: int, stop_event: threading.Event, peer_id: str) -> None:
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind((bind_host, bind_port))
    rx.settimeout(0.5)

    chunks: dict[int, bytes] = {}
    frame_start: int | None = None
    frames = 0
    print(f"[{peer_id}] UDP rx listening on {bind_host}:{bind_port}")
    try:
        while not stop_event.is_set():
            try:
                data, addr = rx.recvfrom(4096)
            except socket.timeout:
                continue
            stream_id, seq, flags, payload = unpack_packet(data)
            if flags & FLAG_KEYFRAME:
                chunks.clear()
                frame_start = seq
            chunks[seq] = payload
            if flags & FLAG_EOF:
                ordered = (
                    chunks[k]
                    for k in sorted(chunks)
                    if frame_start is None or k >= frame_start
                )
                frame = b"".join(ordered)
                frames += 1
                meta_tag = "raw"
                payload_body = frame
                try:
                    fid, pts_ms, payload_body = unwrap_frame(frame)
                    meta_tag = f"fid={fid},pts={pts_ms}ms"
                except ValueError:
                    pass
                print(f"[{peer_id}] RX frame #{frames} from {addr}: {len(payload_body)}B ({meta_tag}), stream={stream_id}, parts={len(chunks)}")
                chunks.clear()
    finally:
        rx.close()


async def send_json(writer: asyncio.StreamWriter, payload: dict) -> None:
    writer.write((json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))
    await writer.drain()


async def run_session(args: argparse.Namespace) -> None:
    stop_event = threading.Event()
    rx_thread = threading.Thread(
        target=udp_receiver_thread,
        args=("0.0.0.0", args.udp_port, stop_event, args.peer_id),
        daemon=True,
    )
    rx_thread.start()

    reader, writer = await asyncio.open_connection(args.host, args.port)
    target_peer: dict | None = None

    try:
        await send_json(writer, {"type": "register", "peer_id": args.peer_id, "udp_port": args.udp_port})
        reg = json.loads((await reader.readline()).decode("utf-8"))
        print(f"[{args.peer_id}] reg -> {reg}")

        await send_json(writer, {"type": "join", "room": args.room})
        joined = json.loads((await reader.readline()).decode("utf-8"))
        print(f"[{args.peer_id}] join -> {joined}")

        peers = joined.get("peers") or []
        if peers:
            target_peer = peers[0]

        if target_peer is None and args.role == "sender":
            while target_peer is None:
                try:
                    line = await asyncio.wait_for(reader.readline(), timeout=args.wait_peer)
                except (asyncio.TimeoutError, ConnectionResetError, OSError):
                    break
                if not line:
                    break
                try:
                    msg = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                print(f"[{args.peer_id}] sig <- {msg}")
                if msg.get("type") == "peer_joined":
                    target_peer = {
                        "peer_id": msg["peer_id"],
                        "ip": msg["ip"],
                        "udp_port": msg["udp_port"],
                    }

        if args.role == "sender":
            if not target_peer:
                print(f"[{args.peer_id}] No target peer found")
                return
            tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            seq = 0
            try:
                t0 = time.monotonic()
                for i in range(args.count):
                    frame = bytes(((i + k) % 251 for k in range(args.size)))
                    pts_ms = int((time.monotonic() - t0) * 1000)
                    framed_payload = wrap_frame(i + 1, pts_ms, frame)
                    sent = send_frame(tx, target_peer["ip"], int(target_peer["udp_port"]), framed_payload, seq_base=seq)
                    seq += sent
                    print(
                        f"[{args.peer_id}] TX frame {i + 1}/{args.count} -> "
                        f"{target_peer['ip']}:{target_peer['udp_port']} ({len(frame)}B, {sent} pkts)"
                    )
                    await asyncio.sleep(args.delay)
            finally:
                tx.close()
        else:
            await asyncio.sleep(args.hold)

        await send_json(writer, {"type": "leave"})
    finally:
        stop_event.set()
        rx_thread.join(timeout=1.5)
        writer.close()
        try:
            await writer.wait_closed()
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass
        time.sleep(0.1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Signaling + UDP peer session")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--room", default="lab")
    parser.add_argument("--peer-id", required=True)
    parser.add_argument("--udp-port", type=int, required=True)
    parser.add_argument("--role", choices=("receiver", "sender"), default="receiver")
    parser.add_argument("--wait-peer", type=float, default=5.0)
    parser.add_argument("--hold", type=float, default=2.5)
    parser.add_argument("--size", type=int, default=4000)
    parser.add_argument("--count", type=int, default=2)
    parser.add_argument("--delay", type=float, default=0.1)
    args = parser.parse_args()
    asyncio.run(run_session(args))


if __name__ == "__main__":
    main()
