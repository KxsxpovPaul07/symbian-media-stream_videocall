# -*- coding: utf-8 -*-
"""Minimal Symbian S60v5 video-call UI prototype.

Uses PyS60, PyS60 socket APIs, TCP JSON signaling and the repository UDP
packet format. Camera and graphics APIs are device-dependent and are guarded.
"""

import socket
import threading
import time

import appuifw
import e32

try:
    import camera
except ImportError:
    camera = None

try:
    import graphics
except ImportError:
    graphics = None

try:
    import json
except ImportError:
    import simplejson as json

try:
    text_type = unicode
except NameError:
    text_type = str

from udp_client_proto import (
    FLAG_EOF,
    FLAG_KEYFRAME,
    HEADER_SIZE,
    MAX_PAYLOAD,
    STREAM_VIDEO,
    pack_packet,
    unpack_packet,
)


class VideoCallApp(object):
    def __init__(self):
        self.running = False
        self.target = None
        self.peer_id = "nokia"
        self.room = "lab"
        self.udp_port = 5020
        self.server_host = "127.0.0.1"
        self.server_port = 8443
        self.signaling_sock = None
        self.udp_sock = None
        self.signaling_buffer = ""
        self.canvas = appuifw.Canvas()
        appuifw.app.body = self.canvas
        appuifw.app.title = u"Symbian Media Call"
        appuifw.app.menu = [
            (u"Configure", self.configure),
            (u"Register and join", self.start_call),
            (u"Hang up", self.hangup),
            (u"Exit", self.exit_app),
        ]
        appuifw.app.exit_key_handler = self.exit_app
        self.set_status(u"Idle")

    def set_status(self, text):
        try:
            self.canvas.clear()
            self.canvas.text((10, 20), text)
        except Exception:
            pass

    def configure(self):
        host = appuifw.query(u"Server host", "text")
        if host:
            self.server_host = host
        peer = appuifw.query(u"Peer ID", "text")
        if peer:
            self.peer_id = peer
        room = appuifw.query(u"Room", "text")
        if room:
            self.room = room
        port = appuifw.query(u"UDP port", "number")
        if port is not None:
            self.udp_port = int(port)

    def _send(self, payload):
        if self.signaling_sock is None:
            return
        raw = json.dumps(payload, separators=(",", ":")) + "\n"
        if not isinstance(raw, bytes):
            raw = raw.encode("utf-8")
        self.signaling_sock.sendall(raw)

    def start_call(self):
        if self.running:
            appuifw.note(u"Call already active", "info")
            return
        try:
            self.signaling_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.signaling_sock.settimeout(10)
            self.signaling_sock.connect((self.server_host, self.server_port))

            self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_sock.bind(("0.0.0.0", self.udp_port))

            self._send({
                "type": "register",
                "peer_id": self.peer_id,
                "udp_port": self.udp_port,
            })
            first = self._recv_line()
            self._send({"type": "join", "room": self.room})
            joined = self._recv_line()
            peers = joined.get("peers", []) if isinstance(joined, dict) else []

            self.running = True
            threading.Thread(target=self.signaling_loop, daemon=True).start()
            threading.Thread(target=self.udp_receive_loop, daemon=True).start()
            threading.Thread(target=self.camera_send_loop, daemon=True).start()

            if peers:
                self.target = peers[0]
                self._send({
                    "type": "invite",
                    "to": self.target["peer_id"],
                    "room": self.room,
                })
                self.set_status(u"Connected to %s" % self.target["peer_id"])
            else:
                self.set_status(u"Waiting in room %s" % self.room)
        except Exception as exc:
            appuifw.note(u"Call failed: %s" % text_type(exc), "error")
            self.hangup()

    def _recv_line(self):
        while "\n" not in self.signaling_buffer:
            chunk = self.signaling_sock.recv(1024)
            if not chunk:
                raise IOError("signaling connection closed")
            if isinstance(chunk, bytes):
                chunk = chunk.decode("utf-8", "replace")
            self.signaling_buffer += chunk
        line, self.signaling_buffer = self.signaling_buffer.split("\n", 1)
        return json.loads(line)

    def signaling_loop(self):
        self.signaling_sock.settimeout(0.5)
        while self.running:
            try:
                msg = self._recv_line()
            except socket.timeout:
                continue
            except Exception:
                break
            if not isinstance(msg, dict):
                continue
            mtype = msg.get("type")
            if mtype == "peer_joined":
                self.target = msg
                self.set_status(u"Peer joined: %s" % msg["peer_id"])
            elif mtype in ("peer_left", "hangup"):
                peer_id = msg.get("peer_id") or msg.get("from")
                if self.target and peer_id == self.target.get("peer_id"):
                    self.target = None
                    self.set_status(u"Peer left")
            elif mtype in ("accept", "invite"):
                peer_id = msg.get("from")
                if peer_id:
                    self.target = {"peer_id": peer_id, "ip": msg.get("ip")}
                    self.set_status(u"Call with %s" % peer_id)
            elif mtype == "reject":
                self.target = None
                appuifw.note(u"Call rejected", "info")

    def camera_send_loop(self):
        if camera is None:
            self.set_status(u"Camera API unavailable")
            return
        seq = 0
        frame_id = 0
        temp = "c:\\system\\tmp\\symbian-call.jpg"
        while self.running:
            if self.target:
                try:
                    image = camera.take_photo(size=(176, 144))
                    if hasattr(image, "save"):
                        image.save(temp)
                        with open(temp, "rb") as stream:
                            jpeg = stream.read()
                        if jpeg:
                            frame_id += 1
                            seq += self._send_video_frame(
                                self.target["ip"],
                                int(self.target["udp_port"]),
                                jpeg,
                                seq,
                            )
                except Exception as exc:
                    self.set_status(u"Camera: %s" % text_type(exc))
                    time.sleep(1)
            time.sleep(0.20)

    def _send_video_frame(self, host, port, payload, seq):
        parts = [
            payload[i:i + MAX_PAYLOAD]
            for i in range(0, len(payload), MAX_PAYLOAD)
        ] or [b""]
        for idx, part in enumerate(parts):
            flags = 0
            if idx == 0:
                flags |= FLAG_KEYFRAME
            if idx == len(parts) - 1:
                flags |= FLAG_EOF
            packet = pack_packet(STREAM_VIDEO, seq + idx, part, flags)
            self.udp_sock.sendto(packet, (host, port))
        return len(parts)

    def udp_receive_loop(self):
        self.udp_sock.settimeout(0.5)
        chunks = {}
        frame_start = None
        temp = "c:\\system\\tmp\\symbian-call-rx.jpg"
        while self.running:
            try:
                packet, addr = self.udp_sock.recvfrom(4096)
            except socket.timeout:
                continue
            except Exception:
                break
            try:
                stream_id, seq, flags, payload = unpack_packet(packet)
            except ValueError:
                continue
            if stream_id != STREAM_VIDEO:
                continue
            if flags & FLAG_KEYFRAME:
                chunks.clear()
                frame_start = seq
            chunks[seq] = payload
            if flags & FLAG_EOF:
                jpeg = b"".join(
                    chunks[key]
                    for key in sorted(chunks)
                    if frame_start is None or key >= frame_start
                )
                try:
                    with open(temp, "wb") as stream:
                        stream.write(jpeg)
                    if graphics is not None:
                        image = graphics.Image.open(temp)
                        self.canvas.blit(image)
                except Exception:
                    pass
                chunks.clear()

    def hangup(self):
        if not self.running:
            return
        if self.target:
            try:
                self._send({
                    "type": "hangup",
                    "to": self.target["peer_id"],
                })
            except Exception:
                pass
        try:
            self._send({"type": "leave"})
        except Exception:
            pass
        self.running = False
        self.target = None
        try:
            self.signaling_sock.close()
        except Exception:
            pass
        try:
            self.udp_sock.close()
        except Exception:
            pass
        self.signaling_sock = None
        self.udp_sock = None
        self.set_status(u"Call ended")

    def exit_app(self):
        self.hangup()
        appuifw.app.set_exit()


if __name__ == "__main__":
    app = VideoCallApp()
    appuifw.app.focus = lambda: None
