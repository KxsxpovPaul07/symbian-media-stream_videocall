import asyncio
import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType


class FakeText:
    def __init__(self):
        self.content = ""

    def add(self, value):
        self.content += value


class FakeTimer:
    def after(self, delay, callback):
        self.callback = callback

    def cancel(self):
        pass


class FakeLock:
    def signal(self):
        pass


class PyS60ClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = await asyncio.start_server(
            self.handle_client, "127.0.0.1", 0
        )
        self.port = self.server.sockets[0].getsockname()[1]
        self.client_task = None
        self.original_modules = {
            name: sys.modules.get(name) for name in ("appuifw", "e32")
        }
        self._install_symbian_stubs()

        client_path = (
            Path(__file__).resolve().parents[1]
            / "clients"
            / "s60v5"
            / "video_call_app.py"
        )
        spec = importlib.util.spec_from_file_location("pys60_smoke_client", client_path)
        self.client_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.client_module)

    async def asyncTearDown(self):
        self.server.close()
        await self.server.wait_closed()
        if hasattr(self, "app"):
            self.app.logout()
        if self.client_task:
            await self.client_task
        for name, module in self.original_modules.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module

    def _install_symbian_stubs(self):
        self.responses = iter(("127.0.0.1", "phone-a", "test-room", 5001))
        self.app_state = type("AppState", (), {})()
        appuifw = ModuleType("appuifw")
        appuifw.Text = FakeText
        appuifw.app = self.app_state
        appuifw.query = lambda *args: next(self.responses)
        appuifw.note = lambda *args: None
        e32 = ModuleType("e32")
        e32.Ao_lock = FakeLock
        e32.Ao_timer = FakeTimer
        sys.modules["appuifw"] = appuifw
        sys.modules["e32"] = e32

    async def handle_client(self, reader, writer):
        try:
            while True:
                line = await reader.readline()
                if not line:
                    return
                import json
                message = json.loads(line.decode("utf-8"))
                if message["type"] == "register":
                    response = {"type": "registered", "peer_id": message["peer_id"]}
                elif message["type"] == "join":
                    response = {"type": "joined", "room": message["room"], "peers": []}
                elif message["type"] == "ping":
                    response = {"type": "pong"}
                else:
                    response = {"type": "left"}
                writer.write((json.dumps(response) + "\n").encode("utf-8"))
                try:
                    await writer.drain()
                except (ConnectionError, BrokenPipeError):
                    return
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, BrokenPipeError):
                pass

    async def test_login_reaches_logged_in_state(self):
        self.app = self.client_module.VideoCallApp()
        self.app.server_port = self.port
        try:
            await asyncio.to_thread(self.app.login)
            self.assertTrue(self.app.logged_in)
            self.assertIn("Logged in!", self.app.text.content)
        finally:
            self.app.logout()
        self.assertFalse(self.app.logged_in)
