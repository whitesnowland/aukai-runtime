"""Official Antigravity CLI authentication status and guided login manager."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Dict, Optional

_URL_TERMINATED_RE = re.compile(r"(https://[^\s\"'<>]+)[\s\"'<>]")
_URL_ANY_RE = re.compile(r"https://[^\s\"'<>]+")


class AuthManager:
    """Orchestrates `agy login --status` and `agy login --no-browser` without storing credentials."""

    def __init__(self, agy_bin: str = "agy", assistant_dir: str = "/home/aukai/assistant") -> None:
        self.agy_bin = agy_bin
        self.assistant_dir = assistant_dir
        self._lock = asyncio.Lock()
        self._login_proc: Optional[asyncio.subprocess.Process] = None
        self._login_url: Optional[str] = None

    async def check_authenticated(self, timeout: float = 10.0) -> bool:
        """Check authentication strictly via `agy login --status` exit code (0 = authenticated)."""
        try:
            proc = await asyncio.create_subprocess_exec(
                self.agy_bin,
                "login",
                "--status",
                cwd=self.assistant_dir,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.wait(), timeout=timeout)
            return proc.returncode == 0
        except (OSError, asyncio.TimeoutError):
            return False

    def get_pending_state(self) -> Dict[str, Any]:
        pending = self._login_proc is not None and self._login_proc.returncode is None
        return {
            "pending": pending,
            "login_url": self._login_url if pending else None,
        }

    async def _terminate_login_proc(self) -> None:
        proc = self._login_proc
        self._login_proc = None
        self._login_url = None
        if proc is None or proc.returncode is not None:
            return
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except (ProcessLookupError, asyncio.TimeoutError):
            try:
                proc.kill()
                await proc.wait()
            except ProcessLookupError:
                pass

    async def cancel_login(self) -> Dict[str, Any]:
        async with self._lock:
            await self._terminate_login_proc()
            return {"cancelled": True, "pending": False}

    async def start_login(self, url_timeout: float = 15.0) -> Dict[str, Any]:
        """Start `agy login --no-browser` and return the complete official Google sign-in URL."""
        async with self._lock:
            if await self.check_authenticated():
                await self._terminate_login_proc()
                return {
                    "authenticated": True,
                    "status": "authenticated",
                    "login_url": None,
                }

            await self._terminate_login_proc()

            try:
                proc = await asyncio.create_subprocess_exec(
                    self.agy_bin,
                    "login",
                    "--no-browser",
                    cwd=self.assistant_dir,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
            except OSError as exc:
                return {
                    "authenticated": False,
                    "status": "error",
                    "error": f"Failed to start official Antigravity login: {exc}",
                }

            self._login_proc = proc
            extracted_url: Optional[str] = None
            buffer = ""
            loop = asyncio.get_running_loop()
            deadline = loop.time() + url_timeout

            assert proc.stdout is not None
            while loop.time() < deadline:
                remaining = max(0.05, deadline - loop.time())
                try:
                    chunk = await asyncio.wait_for(proc.stdout.read(4096), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                if not chunk:
                    # EOF: take any complete URL remaining in buffer
                    eof_match = _URL_ANY_RE.search(buffer)
                    if eof_match:
                        extracted_url = eof_match.group(0).rstrip(".,);]")
                    break
                buffer += chunk.decode("utf-8", errors="replace")
                # Wait until the URL is delimited by whitespace/newline so chunk splits never truncate it
                match = _URL_TERMINATED_RE.search(buffer)
                if match:
                    extracted_url = match.group(1).rstrip(".,);]")
                    break

            if not extracted_url:
                await self._terminate_login_proc()
                return {
                    "authenticated": False,
                    "status": "error",
                    "error": "Could not obtain official sign-in URL from agy login --no-browser.",
                }

            self._login_url = extracted_url
            return {
                "authenticated": False,
                "status": "awaiting_code",
                "login_url": extracted_url,
            }

    async def submit_code(self, code: str, complete_timeout: float = 20.0) -> Dict[str, Any]:
        """Forward the authorization code directly to `agy login --no-browser` stdin without logging it."""
        cleaned = (code or "").strip()
        if not cleaned:
            return {
                "authenticated": False,
                "status": "error",
                "error": "Authorization code is required.",
            }

        async with self._lock:
            proc = self._login_proc
            if proc is None or proc.returncode is not None or proc.stdin is None:
                return {
                    "authenticated": False,
                    "status": "error",
                    "error": "No active Antigravity login flow. Start login first.",
                }

            try:
                # Use communicate() to write stdin and drain stdout/stderr concurrently, preventing pipe deadlocks
                await asyncio.wait_for(
                    proc.communicate(input=(cleaned + "\n").encode("utf-8")),
                    timeout=complete_timeout,
                )
            except asyncio.TimeoutError:
                await self._terminate_login_proc()
                return {
                    "authenticated": False,
                    "status": "error",
                    "error": "Timed out waiting for Antigravity login completion.",
                }
            except OSError:
                await self._terminate_login_proc()
                return {
                    "authenticated": False,
                    "status": "error",
                    "error": "Failed to deliver authorization code to agy.",
                }

            self._login_proc = None
            self._login_url = None

            is_auth = await self.check_authenticated()
            return {
                "authenticated": is_auth,
                "status": "authenticated" if is_auth else "failed",
                "error": None if is_auth else "Authentication did not complete. Please try again.",
            }
