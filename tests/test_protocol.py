import asyncio
import struct
import unittest

from media.av_sync import AVSyncTracker
from media.frame_meta import unwrap_frame, wrap_frame
from media.udp_packet import (
    FLAG_EOF,
    FLAG_KEYFRAME,
    HEADER_SIZE,
    MAX_PAYLOAD,
    STREAM_AUDIO,
    STREAM_VIDEO,
    pack_packet,
    unpack_packet,
)
from signaling.server import SignalingServer


class PacketTests(unittest.TestCase):
    def test_round_trip(self):
        payload = b"\xff\xd8test\xff\xd9"
        raw = pack_packet(STREAM_VIDEO, 42, payload, FLAG_KEYFRAME | FLAG_EOF)
        stream_id, seq, flags, decoded = unpack_packet(raw)
        self.assertEqual(len(raw), HEADER_SIZE + len(payload))
        self.assertEqual((stream_id, seq, flags, decoded),
                         (STREAM_VIDEO, 42, FLAG_KEYFRAME | FLAG_EOF, payload))

    def test_rejects_bad_header(self):
        with self.assertRaises(ValueError):
            unpack_packet(b"too short")

    def test_rejects_payload_over_mtu_limit(self):
        with self.assertRaises(ValueError):
            pack_packet(STREAM_VIDEO, 1, b"x" * (MAX_PAYLOAD + 1))

    def test_frame_metadata(self):
        framed = wrap_frame(7, 1250, b"payload")
        frame_id, pts, payload = unwrap_frame(framed)
        self.assertEqual((frame_id, pts, payload), (7, 1250, b"payload"))

    def test_av_sync_tracks_drift(self):
        sync = AVSyncTracker(ref_stream=STREAM_VIDEO, max_drift_ms=120)
        sync.update(STREAM_VIDEO, pts_ms=1000)
        result = sync.update(STREAM_AUDIO, pts_ms=1150)
        self.assertEqual(result["action"], "hold")
        late = sync.update(STREAM_AUDIO, pts_ms=500)
        self.assertEqual(late["action"], "drop_late")


class SignalingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = SignalingServer()
        self.server_task = await asyncio.start_server(
            self.server.handle_client, "127.0.0.1", 0
        )
        self.port = self.server_task.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        self.server_task.close()
        await self.server_task.wait_closed()

    async def open_peer(self, peer_id: str, udp_port: int):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        await self.send(writer, {
            "type": "register",
            "peer_id": peer_id,
            "udp_port": udp_port,
        })
        return reader, writer, await reader.readline()

    async def send(self, writer: asyncio.StreamWriter, payload: dict):
        writer.write(json_line(payload))
        await writer.drain()

    async def test_room_join_and_offer_relay(self):
        reader_a, writer_a, registered_a = await self.open_peer("peer_a", 5001)
        reader_b, writer_b, registered_b = await self.open_peer("peer_b", 5002)
        try:
            self.assertEqual(json_load(registered_a)["type"], "registered")
            self.assertEqual(json_load(registered_b)["type"], "registered")

            await self.send(writer_a, {"type": "join", "room": "lab"})
            joined_a = json_load(await reader_a.readline())
            self.assertEqual(joined_a["peers"], [])

            await self.send(writer_b, {"type": "join", "room": "lab"})
            joined_b = json_load(await reader_b.readline())
            peer_joined_a = json_load(await reader_a.readline())
            self.assertEqual(joined_b["peers"][0]["peer_id"], "peer_a")
            self.assertEqual(peer_joined_a["peer_id"], "peer_b")

            await self.send(writer_a, {
                "type": "offer",
                "to": "peer_b",
                "sdp": "test-sdp",
            })
            offer = json_load(await reader_b.readline())
            self.assertEqual(offer["from"], "peer_a")
            self.assertEqual(offer["sdp"], "test-sdp")
        finally:
            writer_a.close()
            writer_b.close()
            await asyncio.gather(writer_a.wait_closed(), writer_b.wait_closed())

    async def test_invalid_register(self):
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        try:
            await self.send(writer, {"type": "register", "peer_id": "", "udp_port": 5001})
            result = json_load(await reader.readline())
            self.assertEqual(result["error"], "invalid_peer_id")
        finally:
            writer.close()
            await writer.wait_closed()


def json_line(payload: dict) -> bytes:
    import json
    return (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")


def json_load(raw: bytes) -> dict:
    import json
    return json.loads(raw.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
