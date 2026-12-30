#!/usr/bin/env python3
"""Lightweight HTTP + RFC 6455 WebSocket ACP bridge server for Aukai Runtime.

Zero external dependencies (Python 3 stdlib asyncio only).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import signal
import struct
import sys
from typing import Any, Dict, Optional, Set, Tuple
from urllib.parse import parse_qs, urlsplit

try:
    from server.auth_manager import AuthManager
    from server.file_reader import read_workspace_file
except ImportError:  # pragma: no cover - direct script execution inside container
    from auth_manager import AuthManager
    from file_reader import read_workspace_file

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
RUNTIME_VERSION = "0.4.0"
MAX_HTTP_HEADER_BYTES = 16384
MAX_HTTP_BODY_BYTES = 65536
MAX_WS_FRAME_BYTES = 4 * 1024 * 1024


class WebSocketClosed(Exception):
    """Raised when the WebSocket peer closes the connection."""


async def ws_send_frame(writer: asyncio.StreamWriter, opcode: int, payload: bytes) -> None:
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    writer.write(bytes(header) + payload)
    await writer.drain()


async def ws_send_text(writer: asyncio.StreamWriter, text: str) -> None:
    await ws_send_frame(writer, 0x1, text.encode("utf-8"))


async def ws_send_close(writer: asyncio.StreamWriter, code: int = 1000, reason: str = "") -> None:
    payload = struct.pack("!H", code) + reason.encode("utf-8")[:120]
    try:
        await ws_send_frame(writer, 0x8, payload)
    except OSError:
        pass


async def ws_read_message(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> Optional[str]:
    """Read a complete WebSocket text message, handling fragmentation, Ping and Close."""
    fragments: bytearray = bytearray()
    collecting = False

    while True:
        try:
            first_two = await reader.readexactly(2)
            b1, b2 = first_two[0], first_two[1]
            fin = (b1 & 0x80) != 0
            opcode = b1 & 0x0F
            masked = (b2 & 0x80) != 0
            payload_len = b2 & 0x7F

            if payload_len == 126:
                ext = await reader.readexactly(2)
                payload_len = struct.unpack("!H", ext)[0]
            elif payload_len == 127:
                ext = await reader.readexactly(8)
                payload_len = struct.unpack("!Q", ext)[0]

            total_len = (len(fragments) if collecting else 0) + payload_len
            if payload_len > MAX_WS_FRAME_BYTES or total_len > MAX_WS_FRAME_BYTES:
                await ws_send_close(writer, 1009, "Message too large")
                return None

            mask_key = await reader.readexactly(4) if masked else b""
            payload = await reader.readexactly(payload_len) if payload_len > 0 else b""
        except (asyncio.IncompleteReadError, ConnectionError, OSError):
            return None

        if masked and payload:
            payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))

        if opcode == 0x8:  # Close
            await ws_send_close(writer, 1000)
            return None
        if opcode == 0x9:  # Ping
            await ws_send_frame(writer, 0xA, payload)
            continue
        if opcode == 0xA:  # Pong
            continue

        if opcode == 0x1:  # Text
            fragments = bytearray(payload)
            collecting = not fin
            if fin:
                return fragments.decode("utf-8", errors="replace")
        elif opcode == 0x0 and collecting:  # Continuation
            fragments.extend(payload)
            if fin:
                return fragments.decode("utf-8", errors="replace")
        else:
            await ws_send_close(writer, 1003, "Unsupported frame type")
            return None


class AcpSession:
    """Manages one WebSocket client bridged to an isolated `agy acp --stdio` process."""

    def __init__(
        self,
        writer: asyncio.StreamWriter,
        proc: asyncio.subprocess.Process,
    ) -> None:
        self.writer = writer
        self.proc = proc
        self._closed = False

    async def terminate(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.proc.returncode is None:
            try:
                self.proc.terminate()
                await asyncio.wait_for(self.proc.wait(), timeout=3.0)
            except (ProcessLookupError, asyncio.TimeoutError):
                try:
                    self.proc.kill()
                    await self.proc.wait()
                except ProcessLookupError:
                    pass
        try:
            await ws_send_close(self.writer, 1001, "Server shutting down")
            self.writer.close()
        except OSError:
            pass


class AukaiRuntimeServer:
    """HTTP discovery/auth server + WebSocket ACP bridge."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 47821,
        assistant_dir: str = "/home/aukai/assistant",
        agy_bin: str = "agy",
    ) -> None:
        self.host = host
        self.port = port
        self.assistant_dir = assistant_dir
        self.agy_bin = agy_bin
        self.auth_manager = AuthManager(agy_bin=agy_bin, assistant_dir=assistant_dir)
        self.active_sessions: Set[AcpSession] = set()
        self._server: Optional[asyncio.AbstractServer] = None

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._handle_client, self.host, self.port)
        sock = self._server.sockets[0]
        self.port = int(sock.getsockname()[1])
        return self.port

    async def shutdown(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        await self.auth_manager.cancel_login()
        sessions = list(self.active_sessions)
        for session in sessions:
            await session.terminate()
        self.active_sessions.clear()

    async def _send_http_json(
        self, writer: asyncio.StreamWriter, status_code: int, status_text: str, payload: Dict[str, Any]
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = (
            f"HTTP/1.1 {status_code} {status_text}\r\n"
            "Content-Type: application/json; charset=utf-8\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n\r\n"
        ).encode("ascii")
        writer.write(headers + body)
        await writer.drain()

    async def _read_http_request(
        self, reader: asyncio.StreamReader
    ) -> Optional[Tuple[str, str, str, Dict[str, str], bytes]]:
        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10.0)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, OSError):
            return None

        if len(raw_head) > MAX_HTTP_HEADER_BYTES:
            return None

        lines = raw_head.decode("iso-8859-1", errors="replace").split("\r\n")
        if not lines or len(lines[0].split(" ")) < 2:
            return None

        method, raw_target = lines[0].split(" ")[:2]
        split_target = urlsplit(raw_target)
        path = split_target.path
        query = split_target.query
        headers: Dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        body = b""
        content_length = int(headers.get("content-length", "0") or "0")
        if content_length > MAX_HTTP_BODY_BYTES:
            return None
        if content_length > 0:
            try:
                body = await asyncio.wait_for(reader.readexactly(content_length), timeout=10.0)
            except (asyncio.IncompleteReadError, asyncio.TimeoutError, OSError):
                return None

        return method.upper(), path, query, headers, body

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        keep_open = False
        try:
            req = await self._read_http_request(reader)
            if req is None:
                return
            method, path, query, headers, body = req

            if method == "GET" and path == "/health":
                authenticated = await self.auth_manager.check_authenticated()
                payload = {
                    "service": "aukai-runtime",
                    "status": "ok",
                    "version": RUNTIME_VERSION,
                    "protocol": "acp",
                    "acp_path": "/acp",
                    "files_path": "/files",
                    "authenticated": authenticated,
                    "active_sessions": len(self.active_sessions),
                }
                await self._send_http_json(writer, 200, "OK", payload)
                return

            if path == "/files":
                if method != "GET":
                    await self._send_http_json(
                        writer,
                        405,
                        "Method Not Allowed",
                        {"error": "method_not_allowed", "message": "Only GET is allowed on /files."},
                    )
                    return
                params = parse_qs(query, keep_blank_values=True)
                raw_file_path = params["path"][0] if "path" in params and params["path"] else None
                status_code, status_text, file_payload = await asyncio.to_thread(
                    read_workspace_file, self.assistant_dir, raw_file_path
                )
                await self._send_http_json(writer, status_code, status_text, file_payload)
                return

            if method == "GET" and path == "/auth/login/status":
                authenticated = await self.auth_manager.check_authenticated()
                state = self.auth_manager.get_pending_state()
                await self._send_http_json(
                    writer,
                    200,
                    "OK",
                    {
                        "authenticated": authenticated,
                        "pending": state["pending"],
                        "login_url": state["login_url"],
                    },
                )
                return

            if method == "POST" and path == "/auth/login/start":
                result = await self.auth_manager.start_login()
                status_code = 200 if result.get("status") != "error" else 500
                await self._send_http_json(
                    writer, status_code, "OK" if status_code == 200 else "Internal Server Error", result
                )
                return

            if method == "POST" and path == "/auth/login/code":
                try:
                    data = json.loads(body.decode("utf-8") or "{}")
                except ValueError:
                    await self._send_http_json(
                        writer, 400, "Bad Request", {"authenticated": False, "error": "Invalid JSON body."}
                    )
                    return
                code = data.get("code", "") if isinstance(data, dict) else ""
                result = await self.auth_manager.submit_code(str(code))
                status_code = 200 if result.get("authenticated") else 400
                await self._send_http_json(
                    writer, status_code, "OK" if status_code == 200 else "Bad Request", result
                )
                return

            if method == "POST" and path == "/auth/login/cancel":
                result = await self.auth_manager.cancel_login()
                await self._send_http_json(writer, 200, "OK", result)
                return

            if method == "GET" and path == "/acp":
                upgrade = headers.get("upgrade", "").lower()
                ws_key = headers.get("sec-websocket-key", "")
                if upgrade != "websocket" or not ws_key:
                    await self._send_http_json(
                        writer,
                        426,
                        "Upgrade Required",
                        {"error": "WebSocket upgrade required on /acp."},
                    )
                    return
                keep_open = True
                await self._handle_acp_websocket(reader, writer, ws_key)
                return

            await self._send_http_json(writer, 404, "Not Found", {"error": "Endpoint not found."})
        except Exception:
            try:
                if not keep_open:
                    await self._send_http_json(
                        writer, 500, "Internal Server Error", {"error": "Internal runtime error."}
                    )
            except OSError:
                pass
        finally:
            if not keep_open:
                try:
                    writer.close()
                    await writer.wait_closed()
                except OSError:
                    pass

    async def _handle_acp_websocket(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, ws_key: str
    ) -> None:
        accept = base64.b64encode(hashlib.sha1((ws_key + WS_GUID).encode("ascii")).digest()).decode("ascii")
        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        ).encode("ascii")
        writer.write(handshake)
        await writer.drain()

        authenticated = await self.auth_manager.check_authenticated()
        if not authenticated:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32001,
                    "message": "Authentication required. Complete Antigravity login before opening an ACP session.",
                },
            }
            await ws_send_text(writer, json.dumps(err))
            await ws_send_close(writer, 4401, "Authentication required")
            try:
                writer.close()
                await writer.wait_closed()
            except OSError:
                pass
            return

        cmd = [self.agy_bin, "acp", "--stdio", "--dangerously-skip-permissions"]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=self.assistant_dir,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=MAX_WS_FRAME_BYTES,
            )
        except OSError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32002, "message": f"Failed to start agy acp: {exc}"},
            }
            await ws_send_text(writer, json.dumps(err))
            await ws_send_close(writer, 1011, "ACP backend failed")
            try:
                writer.close()
                await writer.wait_closed()
            except OSError:
                pass
            return

        session = AcpSession(writer, proc)
        self.active_sessions.add(session)

        async def ws_to_proc() -> None:
            assert proc.stdin is not None
            while True:
                msg = await ws_read_message(reader, writer)
                if msg is None:
                    break
                try:
                    parsed = json.loads(msg)
                    if not isinstance(parsed, dict):
                        raise ValueError("JSON-RPC payload must be an object")
                except ValueError:
                    parse_err = {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": "Parse error: invalid JSON-RPC payload."},
                    }
                    await ws_send_text(writer, json.dumps(parse_err))
                    continue

                line = (json.dumps(parsed, separators=(",", ":")) + "\n").encode("utf-8")
                try:
                    proc.stdin.write(line)
                    await proc.stdin.drain()
                except OSError:
                    break

        async def proc_to_ws() -> None:
            assert proc.stdout is not None
            while True:
                raw_line = await proc.stdout.readline()
                if not raw_line:
                    break
                text_line = raw_line.decode("utf-8", errors="replace").strip()
                if not text_line:
                    continue

                try:
                    await ws_send_text(writer, text_line)
                except OSError:
                    break

        t_in = asyncio.create_task(ws_to_proc())
        t_out = asyncio.create_task(proc_to_ws())
        try:
            done, pending = await asyncio.wait({t_in, t_out}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                task.exception() if not task.cancelled() else None
        except Exception:
            pass
        finally:
            self.active_sessions.discard(session)
            await session.terminate()
            try:
                await writer.wait_closed()
            except OSError:
                pass


async def _run_forever() -> None:
    host = os.environ.get("AUKAI_HOST", "0.0.0.0")
    port = int(os.environ.get("AUKAI_PORT", "47821"))
    assistant_dir = os.environ.get("AUKAI_DATA_DIR", "/home/aukai/assistant")
    agy_bin = os.environ.get("AUKAI_AGY_BIN", "agy")

    server = AukaiRuntimeServer(
        host=host,
        port=port,
        assistant_dir=assistant_dir,
        agy_bin=agy_bin,
    )
    bound_port = await server.start()
    print(f"aukai-runtime ACP server listening on {host}:{bound_port}", flush=True)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _request_stop() -> None:
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _request_stop)
        except NotImplementedError:
            pass

    try:
        await stop_event.wait()
    finally:
        await server.shutdown()


def main() -> None:
    try:
        asyncio.run(_run_forever())
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
