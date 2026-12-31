# -*- coding: utf-8 -*-
"""PyS60 2.5 signaling smoke test for S60 3rd Edition and 5th Edition."""

import errno
import socket
import sys

import appuifw
import e32

try:
    import json
except ImportError:
    import simplejson as json

try:
    text_type = unicode
except NameError:
    text_type = str


class VideoCallApp(object):
    def __init__(self):
        self.lock = e32.Ao_lock()
        self.timer = e32.Ao_timer()
        self.sock = None
        self.buffer = ""
        self.logged_in = False
        self.server_port = 8443
        self.text = appuifw.Text()
        appuifw.app.body = self.text
        appuifw.app.title = u"Symbian Video Call"
        appuifw.app.menu = [
            (u"Log in", self.login),
            (u"Log out", self.logout),
            (u"Exit", self.exit_app),
        ]
        appuifw.app.exit_key_handler = self.exit_app
        self._write(u"Not logged in")

    def _write(self, message):
        self.text.add(message + u"\n")

    def _send(self, payload):
        data = json.dumps(payload, separators=(",", ":")) + "\n"
        data = data.encode("utf-8")
        self.sock.sendall(data)

    def _readline(self):
        while "\n" not in self.buffer:
            chunk = self.sock.recv(1024)
            if not chunk:
                raise IOError("signaling connection closed")
            if not isinstance(chunk, str):
                chunk = chunk.decode("utf-8")
            self.buffer += chunk
        line, self.buffer = self.buffer.split("\n", 1)
        return json.loads(line)

    def login(self):
        if self.logged_in:
            appuifw.note(u"Already logged in", "info")
            return

        host = appuifw.query(u"Signaling server", "text")
        if not host:
            return
        peer_id = appuifw.query(u"Peer ID", "text")
        if not peer_id:
            return
        room = appuifw.query(u"Room", "text")
        if not room:
            room = u"lab"
        udp_port = appuifw.query(u"UDP port", "number")
        if udp_port is None:
            return

        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(10.0)
            self.sock.connect((host, self.server_port))
            self._send({
                "type": "register",
                "peer_id": peer_id,
                "udp_port": int(udp_port),
            })
            registered = self._readline()
            if registered.get("type") != "registered":
                raise IOError("registration rejected: %s" % registered)

            self._send({"type": "join", "room": room})
            joined = self._readline()
            if joined.get("type") != "joined":
                raise IOError("room join failed: %s" % joined)

            self.logged_in = True
            self.sock.settimeout(0.0)
            self._write(u"Logged in! Peer: %s, room: %s" % (peer_id, room))
            self._poll()
        except Exception:
            exc = sys.exc_info()[1]
            self._write(u"Login failed: %s" % text_type(exc))
            self._close_socket()

    def _poll(self):
        if not self.logged_in or self.sock is None:
            return
        try:
            while True:
                chunk = self.sock.recv(1024)
                if not chunk:
                    raise IOError("signaling connection closed")
                if not isinstance(chunk, str):
                    chunk = chunk.decode("utf-8")
                self.buffer += chunk
                while "\n" in self.buffer:
                    line, self.buffer = self.buffer.split("\n", 1)
                    message = json.loads(line)
                    self._write(u"Server: %s" % message.get("type", "message"))
        except socket.error:
            exc = sys.exc_info()[1]
            error_number = getattr(exc, "errno", None)
            if error_number is None and exc.args:
                error_number = exc.args[0]
            if error_number not in (
                errno.EAGAIN,
                errno.EWOULDBLOCK,
                getattr(errno, "WSAEWOULDBLOCK", 10035),
            ):
                self._write(u"Connection error: %s" % text_type(exc))
                self.logout()
                return
        except Exception:
            exc = sys.exc_info()[1]
            self._write(u"Connection error: %s" % text_type(exc))
            self.logout()
            return
        self.timer.after(1.0, self._heartbeat)

    def _heartbeat(self):
        if not self.logged_in or self.sock is None:
            return
        try:
            self._send({"type": "ping"})
            self._poll()
        except Exception:
            exc = sys.exc_info()[1]
            self._write(u"Connection error: %s" % text_type(exc))
            self.logout()

    def logout(self):
        if self.sock is not None:
            try:
                self._send({"type": "leave"})
            except Exception:
                pass
        self.logged_in = False
        self.timer.cancel()
        self._close_socket()
        self._write(u"Logged out")

    def _close_socket(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except Exception:
                pass
        self.sock = None
        self.buffer = ""

    def exit_app(self):
        self.logout()
        self.lock.signal()


if __name__ == "__main__":
    app = VideoCallApp()
    app.lock.wait()
