#!/usr/bin/env python3
"""Confined, read-only workspace file reader for Aukai Runtime.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import errno
import os
import stat
from typing import Any, Dict, Optional, Tuple
from urllib.parse import unquote, urlsplit

MAX_FILE_BYTES = 1024 * 1024  # 1 MiB


def _has_control_chars(value: str) -> bool:
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            return True
    return False


def _is_within_root(root_real: str, target_real: str) -> bool:
    try:
        return os.path.commonpath([root_real, target_real]) == root_real
    except ValueError:
        return False


def _normalize_candidate(
    assistant_dir: str, root_real: str, raw_path: str
) -> Tuple[Optional[str], Optional[Tuple[int, str, Dict[str, Any]]]]:
    # Reject control characters (including CR/LF/TAB/NUL) before trimming spaces
    if _has_control_chars(raw_path):
        return None, (
            400,
            "Bad Request",
            {"error": "invalid_path", "message": "Missing or invalid file path."},
        )

    trimmed = raw_path.strip(" ")
    if not trimmed:
        return None, (
            400,
            "Bad Request",
            {"error": "invalid_path", "message": "Missing or invalid file path."},
        )

    cleaned = trimmed
    if cleaned.lower().startswith("file:"):
        parsed = urlsplit(cleaned)
        if parsed.netloc and parsed.netloc.lower() != "localhost":
            return None, (
                403,
                "Forbidden",
                {"error": "forbidden", "message": "Access outside the assistant workspace is not allowed."},
            )
        cleaned = unquote(parsed.path)
        if _has_control_chars(cleaned):
            return None, (
                400,
                "Bad Request",
                {"error": "invalid_path", "message": "Missing or invalid file path."},
            )
        # Reject UNC / double-slash paths before stripping leading slash or resolving realpath
        if cleaned.startswith("//") or cleaned.startswith("\\\\") or cleaned.startswith("/\\\\"):
            return None, (
                403,
                "Forbidden",
                {"error": "forbidden", "message": "Access outside the assistant workspace is not allowed."},
            )
        if os.name == "nt" and len(cleaned) >= 3 and cleaned[0] == "/" and cleaned[2] == ":":
            cleaned = cleaned[1:]
    else:
        # Discard any URI fragment (#L10-L20, #heading, etc.) per BR-02
        if "#" in cleaned:
            cleaned = cleaned.split("#", 1)[0].strip(" ")

    if not cleaned or _has_control_chars(cleaned):
        return None, (
            400,
            "Bad Request",
            {"error": "invalid_path", "message": "Missing or invalid file path."},
        )

    # Reject explicit non-file URI schemes such as http:, javascript:, cmd:, etc.
    if ":" in cleaned:
        colon_idx = cleaned.find(":")
        is_windows_drive = (
            colon_idx == 1
            and cleaned[0].isalpha()
            and len(cleaned) > 2
            and cleaned[2] in ("/", "\\")
        )
        if not is_windows_drive and colon_idx > 0 and cleaned[0].isalpha():
            scheme = cleaned[:colon_idx]
            if all(ch.isalnum() or ch in "+-." for ch in scheme):
                return None, (
                    400,
                    "Bad Request",
                    {"error": "invalid_path", "message": "Unsupported path scheme."},
                )

    normalized_slashes = cleaned.replace("\\", "/")

    # Reject UNC / double-slash network paths before touching the filesystem
    if normalized_slashes.startswith("//") or cleaned.startswith("\\\\"):
        return None, (
            403,
            "Forbidden",
            {"error": "forbidden", "message": "Access outside the assistant workspace is not allowed."},
        )

    # Absolute path check (POSIX /... or Windows drive X:/...)
    if normalized_slashes.startswith("/") or os.path.isabs(normalized_slashes):
        abs_candidate = os.path.normpath(normalized_slashes)
        cfg_norm = os.path.normpath(assistant_dir)
        try:
            in_cfg = os.path.commonpath([cfg_norm, abs_candidate]) == cfg_norm
        except ValueError:
            in_cfg = False
        if in_cfg:
            rel_from_cfg = os.path.relpath(abs_candidate, cfg_norm)
            if rel_from_cfg == ".":
                return root_real, None
            return os.path.join(root_real, rel_from_cfg), None
        return abs_candidate, None

    # Relative path inside assistant_dir
    rel_parts = [part for part in normalized_slashes.split("/") if part not in ("", ".")]
    if not rel_parts:
        return None, (
            400,
            "Bad Request",
            {"error": "invalid_path", "message": "Missing or invalid file path."},
        )

    return os.path.join(root_real, *rel_parts), None


def _read_bounded_regular_file(
    target_real: str, max_bytes: int
) -> Tuple[Optional[bytes], Optional[Tuple[int, str, Dict[str, Any]]]]:
    flags = os.O_RDONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW

    try:
        fd = os.open(target_real, flags)
    except PermissionError:
        return None, (
            403,
            "Forbidden",
            {"error": "forbidden", "message": "Permission denied while reading file."},
        )
    except OSError as exc:
        if exc.errno in (errno.ELOOP,):
            return None, (
                403,
                "Forbidden",
                {"error": "forbidden", "message": "Access outside the assistant workspace is not allowed."},
            )
        return None, (
            404,
            "Not Found",
            {"error": "not_found", "message": "File not found in the assistant workspace."},
        )

    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(fd)
            return None, (
                404,
                "Not Found",
                {"error": "not_found", "message": "File not found in the assistant workspace."},
            )
        if st.st_size > max_bytes:
            os.close(fd)
            return None, (
                413,
                "Payload Too Large",
                {
                    "error": "file_too_large",
                    "max_bytes": max_bytes,
                    "message": "File exceeds the maximum supported size for viewing.",
                },
            )
        with os.fdopen(fd, "rb") as fh:
            raw_bytes = fh.read(max_bytes + 1)
    except PermissionError:
        try:
            os.close(fd)
        except OSError:
            pass
        return None, (
            403,
            "Forbidden",
            {"error": "forbidden", "message": "Permission denied while reading file."},
        )
    except OSError:
        try:
            os.close(fd)
        except OSError:
            pass
        return None, (
            404,
            "Not Found",
            {"error": "not_found", "message": "File could not be read."},
        )

    if len(raw_bytes) > max_bytes:
        return None, (
            413,
            "Payload Too Large",
            {
                "error": "file_too_large",
                "max_bytes": max_bytes,
                "message": "File exceeds the maximum supported size for viewing.",
            },
        )

    return raw_bytes, None


def read_workspace_file(
    assistant_dir: str,
    raw_path: Optional[str],
    max_bytes: int = MAX_FILE_BYTES,
) -> Tuple[int, str, Dict[str, Any]]:
    """Read a UTF-8 text file strictly confined to `assistant_dir`.

    Returns `(http_status_code, http_status_text, json_payload)`.
    Never leaks host/container filesystem paths in error responses.
    """
    if raw_path is None or not isinstance(raw_path, str):
        return (
            400,
            "Bad Request",
            {"error": "invalid_path", "message": "Query parameter 'path' is required."},
        )

    root_real = os.path.realpath(assistant_dir)
    candidate, norm_err = _normalize_candidate(assistant_dir, root_real, raw_path)
    if norm_err is not None:
        return norm_err
    assert candidate is not None

    # Resolve symlinks and '..' segments before checking existence so outside targets always yield 403
    target_real = os.path.realpath(candidate)
    if not _is_within_root(root_real, target_real):
        return (
            403,
            "Forbidden",
            {"error": "forbidden", "message": "Access outside the assistant workspace is not allowed."},
        )

    if target_real == root_real:
        return (
            404,
            "Not Found",
            {"error": "not_found", "message": "File not found in the assistant workspace."},
        )

    raw_bytes, read_err = _read_bounded_regular_file(target_real, max_bytes)
    if read_err is not None:
        return read_err
    assert raw_bytes is not None

    if b"\x00" in raw_bytes:
        return (
            415,
            "Unsupported Media Type",
            {
                "error": "binary_not_supported",
                "message": "Binary files are not supported by the text file reader.",
            },
        )

    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return (
            415,
            "Unsupported Media Type",
            {
                "error": "binary_not_supported",
                "message": "Only UTF-8 text files are supported.",
            },
        )

    rel_path = os.path.relpath(target_real, root_real).replace(os.sep, "/")
    name = os.path.basename(target_real)
    extension = os.path.splitext(name)[1].lower()

    return (
        200,
        "OK",
        {
            "path": rel_path,
            "name": name,
            "extension": extension,
            "size_bytes": len(raw_bytes),
            "encoding": "utf-8",
            "content": content,
        },
    )
