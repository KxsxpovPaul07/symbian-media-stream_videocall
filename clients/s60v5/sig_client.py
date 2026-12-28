# -*- coding: utf-8 -*-
"""Minimal S60v5-compatible TCP JSON signaling client (blocking sockets)."""

import socket

try:
    import json
except ImportError:
    import simplejson as json


class SignalingClient(object):
    def __init__(self, host, port=8443, timeout=10.0):
        self.host = host
        self.port = int(port)
        self.timeout = timeout
        self.sock = None
        self._buf = ""

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect((self.host, self.port))

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    def send_json(self, payload):
        if self.sock is None:
            raise RuntimeError("not connected")
        raw = json.dumps(payload, separators=(",", ":")) + "\n"
        if not isinstance(raw, bytes):
            raw = raw.encode("utf-8")
        self.sock.sendall(raw)

    def recv_json(self):
        if self.sock is None:
            raise RuntimeError("not connected")
        max_buf = 65536
        while "\n" not in self._buf:
            chunk = self.sock.recv(1024)
            if not chunk:
                return None
            if isinstance(chunk, bytes):
                chunk = chunk.decode("utf-8", "replace")
            self._buf += chunk
            if len(self._buf) > max_buf:
                self._buf = self._buf[-max_buf:]
                raise ValueError("signaling buffer overflow")
        line, self._buf = self._buf.split("\n", 1)
        line = line.strip()
        if not line:
            return None
        return json.loads(line)

    def register(self, peer_id, udp_port):
        self.send_json({
            "type": "register",
            "peer_id": peer_id,
            "udp_port": int(udp_port),
        })
        return self.recv_json()

    def join(self, room):
        self.send_json({
            "type": "join",
            "room": room,
        })
        return self.recv_json()

    def leave(self):
        self.send_json({"type": "leave"})


def main():
    cli = SignalingClient("127.0.0.1", 8443, timeout=5.0)
    cli.connect()
    try:
        print("reg -> %r" % (cli.register("nokia5800", 5020),))
        print("join -> %r" % (cli.join("lab"),))
        cli.leave()
    finally:
        cli.close()


if __name__ == "__main__":
    main()
