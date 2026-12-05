"""Shared config, state, and Windows process helpers for Antigravity Discord RPC."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
from typing import Any

CONFIG_PATH = Path.home() / ".gemini" / "config" / "discord-rpc.json"
RUNTIME_DIR = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    / "antigravity-discord-rpc"
)
STATE_PATH = RUNTIME_DIR / "state.json"
PID_PATH = RUNTIME_DIR / "daemon.pid"
LOG_PATH = RUNTIME_DIR / "daemon.log"

DEFAULT_CONFIG: dict[str, Any] = {
    "client_id": "",
    "lang": "ru",
    "large_image": "antigravity",
    "large_text": "Antigravity 2.0",
    "small_image": "",
    "show_workspace": True,
    "show_model": True,
    "show_tool": True,
    "show_file": False,
    "idle_timeout_seconds": 300,
}

_TH32CS_SNAPPROCESS = 0x00000002
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def load_config() -> dict[str, Any]:
    """Load user configuration from CONFIG_PATH merged with defaults."""
    cfg = dict(DEFAULT_CONFIG)
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cfg.update(raw)
    except (OSError, ValueError):
        pass
    return cfg


def is_valid_client_id(client_id: Any) -> bool:
    """Return True if client_id looks like a real Discord Application ID."""
    if not isinstance(client_id, str):
        return False
    cid = client_id.strip()
    return cid.isdigit() and 15 <= len(cid) <= 22


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    """Atomically write JSON to disk to prevent partial reads."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path) -> dict[str, Any] | None:
    """Read a JSON object from disk, returning None on error."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def is_pid_alive(pid: int) -> bool:
    """Check whether a Windows process with the given PID is still running."""
    if pid <= 0:
        return False
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return exit_code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def is_antigravity_running() -> bool:
    """Return True if Antigravity.exe is currently running."""
    kernel32 = ctypes.windll.kernel32
    snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if snapshot == _INVALID_HANDLE_VALUE:
        return True  # Fail open so transient errors don't kill the daemon.
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return True
        while True:
            if entry.szExeFile.lower() == "antigravity.exe":
                return True
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
        return False
    finally:
        kernel32.CloseHandle(snapshot)
