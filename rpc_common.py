"""Shared config, state, and cross-platform process helpers for Antigravity Discord RPC."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

CONFIG_PATH = Path.home() / ".gemini" / "config" / "discord-rpc.json"


def _get_runtime_dir() -> Path:
    if IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return base / "antigravity-discord-rpc"
    if IS_MACOS:
        return Path.home() / "Library" / "Application Support" / "antigravity-discord-rpc"
    base = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local" / "state")))
    return base / "antigravity-discord-rpc"


RUNTIME_DIR = _get_runtime_dir()
STATE_PATH = RUNTIME_DIR / "state.json"
PID_PATH = RUNTIME_DIR / "daemon.pid"
LOCK_PATH = RUNTIME_DIR / "daemon.lock"
LOG_PATH = RUNTIME_DIR / "daemon.log"

DEFAULT_CLIENT_ID = "1578559036704694455"

DEFAULT_CONFIG: dict[str, Any] = {
    "client_id": DEFAULT_CLIENT_ID,
    "lang": "en",
    "large_image": "antigravity",
    "large_text": "Antigravity 2.0",
    "small_image": "auto",
    "show_workspace": False,
    "show_model": True,
    "show_tool": True,
    "show_file": False,
    "idle_timeout_seconds": 300,
}

if IS_WINDOWS:
    from ctypes import wintypes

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
    if not is_valid_client_id(cfg.get("client_id")):
        cfg["client_id"] = DEFAULT_CLIENT_ID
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
    """Check whether a process with the given PID is still running."""
    if pid <= 0:
        return False
    if IS_WINDOWS:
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
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def is_antigravity_running() -> bool:
    """Return True if the Antigravity desktop process is currently running."""
    if IS_WINDOWS:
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

    if sys.platform.startswith("linux"):
        proc = Path("/proc")
        if proc.is_dir():
            try:
                for entry in proc.iterdir():
                    if not entry.name.isdigit():
                        continue
                    try:
                        comm = (entry / "comm").read_text(encoding="utf-8", errors="ignore")
                        if "antigravity" in comm.lower():
                            return True
                    except OSError:
                        continue
                return False
            except OSError:
                pass

    try:
        out = subprocess.check_output(
            ["ps", "-eo", "comm="],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=2,
        )
        return any("antigravity" in line.lower() for line in out.splitlines())
    except Exception:
        return True
