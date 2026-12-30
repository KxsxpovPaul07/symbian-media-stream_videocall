import asyncio
import json
import time

HOST = "0.0.0.0"
PORT = 8443


class SignalingServer:
    def __init__(self) -> None:
        self.peers: dict[str, dict] = {}
        self.rooms: dict[str, set[str]] = {}

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        addr = writer.get_extra_info("peername")
        peer_id: str | None = None
        try:
            while not reader.at_eof():
                line = await reader.readline()
                if not line:
                    break
                raw = line.decode("utf-8", errors="replace").strip()
                if not raw:
                    continue
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    await self._send(writer, {"type": "error", "error": "invalid_json"})
                    continue
                if not isinstance(msg, dict):
                    await self._send(writer, {"type": "error", "error": "invalid_message"})
                    continue

                mtype = msg.get("type")
                if mtype == "ping":
                    if peer_id and peer_id in self.peers:
                        self.peers[peer_id]["last_seen"] = time.time()
                    await self._send(writer, {"type": "pong", "ts": time.time()})

                elif mtype == "register":
                    peer_id = str(msg.get("peer_id") or "").strip()
                    if not peer_id or len(peer_id) > 64:
                        await self._send(writer, {"type": "error", "error": "invalid_peer_id"})
                        peer_id = None
                        continue
                    try:
                        udp_port = int(msg.get("udp_port") or 0)
                    except (TypeError, ValueError):
                        await self._send(writer, {"type": "error", "error": "invalid_udp_port"})
                        continue
                    if udp_port < 0 or udp_port > 65535:
                        await self._send(writer, {"type": "error", "error": "invalid_udp_port"})
                        continue

                    old = self.peers.get(peer_id)
                    if old and old["writer"] is not writer:
                        await self._send(old["writer"], {"type": "replaced"})
                        old["writer"].close()

                    self.peers[peer_id] = {
                        "writer": writer,
                        "ip": addr[0],
                        "tcp_port": addr[1],
                        "udp_port": udp_port,
                        "room": None,
                        "last_seen": time.time(),
                    }
                    await self._send(writer, {
                        "type": "registered",
                        "peer_id": peer_id,
                        "ip": addr[0],
                    })

                elif mtype == "join":
                    if not peer_id or peer_id not in self.peers:
                        await self._send(writer, {"type": "error", "error": "not_registered"})
                        continue
                    room = str(msg.get("room") or "default").strip()
                    if not room or len(room) > 128:
                        await self._send(writer, {"type": "error", "error": "invalid_room"})
                        continue
                    old_room = self.peers[peer_id]["room"]
                    if old_room == room:
                        members = self._room_members(room, peer_id)
                        await self._send(writer, {"type": "joined", "room": room, "peers": members})
                        continue

                    if old_room:
                        self._leave_room(peer_id)
                    self.rooms.setdefault(room, set()).add(peer_id)
                    self.peers[peer_id]["room"] = room
                    self.peers[peer_id]["last_seen"] = time.time()

                    members = self._room_members(room, peer_id)
                    await self._send(writer, {"type": "joined", "room": room, "peers": members})
                    await self._broadcast_room(room, peer_id, {
                        "type": "peer_joined",
                        "peer_id": peer_id,
                        "ip": addr[0],
                        "udp_port": self.peers[peer_id]["udp_port"],
                    })

                elif mtype in ("offer", "answer", "candidate", "invite", "accept", "reject", "hangup"):
                    target = str(msg.get("to") or "").strip()
                    if not peer_id or peer_id not in self.peers:
                        await self._send(writer, {"type": "error", "error": "not_registered"})
                    elif not target or target == peer_id:
                        await self._send(writer, {"type": "error", "error": "invalid_target"})
                    elif target not in self.peers:
                        await self._send(writer, {"type": "error", "error": "target_offline"})
                    else:
                        payload = dict(msg)
                        payload["from"] = peer_id
                        await self._send(self.peers[target]["writer"], payload)
                        self.peers[peer_id]["last_seen"] = time.time()

                elif mtype == "leave":
                    if peer_id:
                        self._leave_room(peer_id)
                        await self._send(writer, {"type": "left"})

                else:
                    await self._send(writer, {"type": "error", "error": "unknown_type"})

        except Exception as exc:
            print(f"[!] {addr}: {exc}")
        finally:
            if peer_id:
                self._leave_room(peer_id)
                self.peers.pop(peer_id, None)
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    def _leave_room(self, peer_id: str) -> None:
        info = self.peers.get(peer_id)
        if not info:
            return
        room = info.get("room")
        if room and room in self.rooms:
            self.rooms[room].discard(peer_id)
            asyncio.create_task(self._broadcast_room(room, peer_id, {
                "type": "peer_left",
                "peer_id": peer_id,
            }))
            if not self.rooms[room]:
                self.rooms.pop(room, None)
        info["room"] = None

    def _room_members(self, room: str, peer_id: str) -> list[dict]:
        return [
            {
                "peer_id": pid,
                "ip": self.peers[pid]["ip"],
                "udp_port": self.peers[pid]["udp_port"],
            }
            for pid in self.rooms.get(room, ())
            if pid != peer_id and pid in self.peers
        ]

    async def _broadcast_room(self, room: str, sender_id: str, payload: dict) -> None:
        for pid in list(self.rooms.get(room, ())):
            if pid == sender_id:
                continue
            peer = self.peers.get(pid)
            if peer:
                await self._send(peer["writer"], payload)

    async def _send(self, writer: asyncio.StreamWriter, payload: dict) -> None:
        data = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        writer.write(data)
        await writer.drain()


async def main() -> None:
    server = SignalingServer()
    srv = await asyncio.start_server(server.handle_client, HOST, PORT)
    print(f"[+] Signaling server listening on {HOST}:{PORT}")
    async with srv:
        await srv.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
