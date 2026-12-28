"""Automated unit and integration tests for Aukai Runtime ACP Server."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import stat
import struct
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from server.aukai_server import AukaiRuntimeServer


FAKE_AGY_SCRIPT = r'''#!/usr/bin/env python3
import json
import os
import sys

AUTH_FILE = os.environ["FAKE_AGY_AUTH_FILE"]
ARGS_LOG = os.environ.get("FAKE_AGY_ARGS_LOG", "")

if ARGS_LOG:
    with open(ARGS_LOG, "a", encoding="utf-8") as fh:
        fh.write(" ".join(sys.argv[1:]) + "\n")

args = sys.argv[1:]
if len(args) >= 2 and args[0] == "login" and args[1] == "--status":
    sys.exit(0 if os.path.exists(AUTH_FILE) else 1)

if len(args) >= 2 and args[0] == "login" and args[1] == "--no-browser":
    print("Open this URL to sign in: https://accounts.google.com/o/oauth2/auth?mock=1", flush=True)
    code = sys.stdin.readline().strip()
    if code == "VALID-CODE-123":
        with open(AUTH_FILE, "w", encoding="utf-8") as fh:
            fh.write("ok\n")
        print("Login successful.", flush=True)
        sys.exit(0)
    print("Invalid code.", flush=True)
    sys.exit(1)

if len(args) >= 1 and args[0] == "acp":
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        msg = json.loads(raw)
        method = msg.get("method")
        req_id = msg.get("id")
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"protocolVersion": 1, "agentInfo": {"name": "fake-agy"}},
            }
            print(json.dumps(resp), flush=True)
        else:
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"echo": method, "pid": os.getpid()},
            }
            print(json.dumps(resp), flush=True)
    sys.exit(0)

sys.exit(2)
'''


async def http_request(
    port: int, method: str, path: str, body: dict | None = None
) -> tuple[int, dict]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    req = (
        f"{method} {path} HTTP/1.1\r\n"
        "Host: 127.0.0.1\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(raw_body)}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii") + raw_body
    writer.write(req)
    await writer.drain()
    raw_resp = await reader.read()
    writer.close()
    await writer.wait_closed()
    head, payload = raw_resp.split(b"\r\n\r\n", 1)
    status_code = int(head.decode("ascii").split(" ")[1])
    return status_code, json.loads(payload.decode("utf-8"))


class SimpleWsClient:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer

    @classmethod
    async def connect(cls, port: int, path: str = "/acp") -> "SimpleWsClient":
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            "Host: 127.0.0.1\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        writer.write(req)
        await writer.drain()
        head = await reader.readuntil(b"\r\n\r\n")
        if b"101 Switching Protocols" not in head:
            raise RuntimeError(f"WebSocket handshake failed: {head!r}")
        return cls(reader, writer)

    async def send_text(self, text: str) -> None:
        data = text.encode("utf-8")
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(data)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        self.writer.write(bytes(header) + mask + masked)
        await self.writer.drain()

    async def recv_text(self, timeout: float = 5.0) -> str:
        first_two = await asyncio.wait_for(self.reader.readexactly(2), timeout=timeout)
        opcode = first_two[0] & 0x0F
        length = first_two[1] & 0x7F
        if length == 126:
            length = struct.unpack("!H", await self.reader.readexactly(2))[0]
        elif length == 127:
            length = struct.unpack("!Q", await self.reader.readexactly(8))[0]
        payload = await self.reader.readexactly(length) if length else b""
        if opcode == 0x8:
            raise EOFError("WebSocket closed")
        return payload.decode("utf-8")

    async def close(self) -> None:
        mask = os.urandom(4)
        payload = struct.pack("!H", 1000)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        try:
            self.writer.write(bytes([0x88, 0x80 | len(payload)]) + mask + masked)
            await self.writer.drain()
        except OSError:
            pass
        try:
            self.writer.close()
            await self.writer.wait_closed()
        except OSError:
            pass


class AcpRuntimeServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.assistant_dir = os.path.join(self.tmp_dir.name, "assistant")
        os.makedirs(os.path.join(self.assistant_dir, "memory"), exist_ok=True)

        self.auth_file = os.path.join(self.tmp_dir.name, "auth-ok")
        self.args_log = os.path.join(self.tmp_dir.name, "agy-args.log")
        self.fake_agy = os.path.join(self.tmp_dir.name, "fake_agy.py")
        with open(self.fake_agy, "w", encoding="utf-8") as fh:
            fh.write(FAKE_AGY_SCRIPT)
        os.chmod(self.fake_agy, stat.S_IRWXU)

        os.environ["FAKE_AGY_AUTH_FILE"] = self.auth_file
        os.environ["FAKE_AGY_ARGS_LOG"] = self.args_log

        self.server = AukaiRuntimeServer(
            host="127.0.0.1",
            port=0,
            assistant_dir=self.assistant_dir,
            agy_bin=self.fake_agy,
        )
        self.port = await self.server.start()

    async def asyncTearDown(self) -> None:
        await self.server.shutdown()
        self.tmp_dir.cleanup()

    async def test_health_unauthenticated_and_guided_login_flow(self) -> None:
        code, health = await http_request(self.port, "GET", "/health")
        self.assertEqual(code, 200)
        self.assertEqual(health["service"], "aukai-runtime")
        self.assertEqual(health["protocol"], "acp")
        self.assertEqual(health["acp_path"], "/acp")
        self.assertFalse(health["authenticated"])
        self.assertEqual(health["active_sessions"], 0)

        # Unauthenticated ACP connection returns structured JSON-RPC error
        ws_unauth = await SimpleWsClient.connect(self.port)
        err_msg = json.loads(await ws_unauth.recv_text())
        self.assertEqual(err_msg["error"]["code"], -32001)
        await ws_unauth.close()

        # Start guided official login
        code, start_res = await http_request(self.port, "POST", "/auth/login/start")
        self.assertEqual(code, 200)
        self.assertEqual(start_res["status"], "awaiting_code")
        self.assertIn("https://accounts.google.com/", start_res["login_url"])

        # Submit authorization code
        code, finish_res = await http_request(
            self.port, "POST", "/auth/login/code", {"code": "VALID-CODE-123"}
        )
        self.assertEqual(code, 200)
        self.assertTrue(finish_res["authenticated"])

        # Health now reports authenticated: true
        code, health2 = await http_request(self.port, "GET", "/health")
        self.assertEqual(code, 200)
        self.assertTrue(health2["authenticated"])

    async def test_concurrent_acp_sessions_yolo_mode_and_cleanup(self) -> None:
        with open(self.auth_file, "w", encoding="utf-8") as fh:
            fh.write("ok\n")

        ws1 = await SimpleWsClient.connect(self.port)
        ws2 = await SimpleWsClient.connect(self.port)

        await ws1.send_text(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        resp1 = json.loads(await ws1.recv_text())
        self.assertEqual(resp1["result"]["agentInfo"]["name"], "fake-agy")

        await ws2.send_text(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        resp2 = json.loads(await ws2.recv_text())
        self.assertEqual(resp2["result"]["agentInfo"]["name"], "fake-agy")

        with open(self.args_log, "r", encoding="utf-8") as fh:
            logged_args = fh.read()
        self.assertIn("acp --stdio --dangerously-skip-permissions", logged_args)

        _, health_two = await http_request(self.port, "GET", "/health")
        self.assertEqual(health_two["active_sessions"], 2)

        # Malformed JSON returns parse error without breaking session
        await ws1.send_text("not-valid-json")
        parse_err = json.loads(await ws1.recv_text())
        self.assertEqual(parse_err["error"]["code"], -32700)

        # Disconnect client 1 -> client 2 remains alive and active_sessions drops to 1
        await ws1.close()
        await asyncio.sleep(0.2)
        _, health_one = await http_request(self.port, "GET", "/health")
        self.assertEqual(health_one["active_sessions"], 1)

        await ws2.send_text(json.dumps({"jsonrpc": "2.0", "id": 4, "method": "ping/test"}))
        resp2_after = json.loads(await ws2.recv_text())
        self.assertEqual(resp2_after["result"]["echo"], "ping/test")

        # Disconnect client 2 -> active_sessions drops to 0
        await ws2.close()
        await asyncio.sleep(0.2)
        _, health_zero = await http_request(self.port, "GET", "/health")
        self.assertEqual(health_zero["active_sessions"], 0)


if __name__ == "__main__":
    unittest.main()
