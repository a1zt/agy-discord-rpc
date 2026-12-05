"""Background Discord Rich Presence IPC daemon for Antigravity 2.0 (stdlib-only)."""

from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import socket
import struct
import sys
import time
from typing import Any, BinaryIO
import uuid

from rpc_common import (
    CONFIG_PATH,
    IS_WINDOWS,
    LOCK_PATH,
    LOG_PATH,
    PID_PATH,
    STATE_PATH,
    atomic_write_json,
    is_antigravity_running,
    is_valid_client_id,
    load_config,
    read_json,
)

if IS_WINDOWS:
    from ctypes import wintypes
    import msvcrt
else:
    import fcntl

_OP_HANDSHAKE = 0
_OP_FRAME = 1
_OP_CLOSE = 2
_OP_PING = 3
_OP_PONG = 4

_MUTEX_NAME = "Local\\AntigravityDiscordRPCDaemon"
_ERROR_ALREADY_EXISTS = 183


def _log(msg: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 256 * 1024:
            LOG_PATH.write_text("", encoding="utf-8")
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {msg}\n")
    except OSError:
        pass


def _unix_ipc_candidates() -> list[Path]:
    dirs: list[Path] = []
    for env_var in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"):
        val = os.environ.get(env_var)
        if val:
            dirs.append(Path(val))
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg:
        dirs.append(Path(xdg) / "app" / "com.discordapp.Discord")
        dirs.append(Path(xdg) / "snap.discord")
    dirs.append(Path("/tmp"))

    seen: set[Path] = set()
    candidates: list[Path] = []
    for base in dirs:
        if base in seen:
            continue
        seen.add(base)
        for idx in range(10):
            candidates.append(base / f"discord-ipc-{idx}")
    return candidates


class DiscordIPCClient:
    """Minimal pure-Python Discord local IPC client (Windows named pipes & Unix sockets)."""

    def __init__(self, client_id: str) -> None:
        self.client_id = client_id
        self._pipe: BinaryIO | None = None
        self._sock: socket.socket | None = None

    @property
    def connected(self) -> bool:
        return self._pipe is not None or self._sock is not None

    def connect(self) -> None:
        self.close()
        if IS_WINDOWS:
            self._connect_windows()
        else:
            self._connect_unix()

    def _connect_windows(self) -> None:
        last_err: Exception | None = None
        for idx in range(10):
            pipe_path = rf"\\.\pipe\discord-ipc-{idx}"
            try:
                pipe = open(pipe_path, "r+b", buffering=0)
            except OSError as exc:
                last_err = exc
                continue
            try:
                self._pipe = pipe
                self._send(_OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
                op, payload = self._read(timeout=4.0)
                if op != _OP_FRAME or payload.get("evt") == "ERROR":
                    raise RuntimeError(f"Discord handshake failed: op={op} payload={payload}")
                return
            except Exception as exc:
                last_err = exc
                self.close()
        raise RuntimeError(f"Could not connect to Discord IPC: {last_err}")

    def _connect_unix(self) -> None:
        last_err: Exception | None = None
        for sock_path in _unix_ipc_candidates():
            if not sock_path.exists():
                continue
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.settimeout(4.0)
            try:
                sock.connect(str(sock_path))
                self._sock = sock
                self._send(_OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
                op, payload = self._read(timeout=4.0)
                if op != _OP_FRAME or payload.get("evt") == "ERROR":
                    raise RuntimeError(f"Discord handshake failed: op={op} payload={payload}")
                return
            except Exception as exc:
                last_err = exc
                self.close()
                try:
                    sock.close()
                except OSError:
                    pass
        raise RuntimeError(f"Could not connect to Discord IPC: {last_err}")

    def close(self) -> None:
        if self._pipe is not None:
            try:
                self._pipe.close()
            except OSError:
                pass
            self._pipe = None
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def set_activity(self, activity: dict[str, Any] | None) -> None:
        if not self.connected:
            raise RuntimeError("Not connected")
        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": os.getpid(),
                "activity": activity,
            },
            "nonce": str(uuid.uuid4()),
        }
        self._send(_OP_FRAME, payload)
        op, resp = self._read(timeout=3.0)
        if op == _OP_CLOSE:
            raise ConnectionError("Discord closed IPC connection")
        if resp.get("evt") == "ERROR":
            raise RuntimeError(f"SET_ACTIVITY error: {resp.get('data')}")

    def _send(self, op: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        packet = struct.pack("<II", op, len(body)) + body
        if self._pipe is not None:
            self._pipe.write(packet)
            self._pipe.flush()
            return
        if self._sock is not None:
            self._sock.sendall(packet)
            return
        raise RuntimeError("Not connected")

    def _wait_pipe_available(self, needed: int, timeout: float) -> bool:
        assert self._pipe is not None
        handle = msvcrt.get_osfhandle(self._pipe.fileno())
        avail = wintypes.DWORD(0)
        deadline = time.monotonic() + timeout
        while True:
            ok = ctypes.windll.kernel32.PeekNamedPipe(
                wintypes.HANDLE(handle),
                None,
                0,
                None,
                ctypes.byref(avail),
                None,
            )
            if not ok:
                raise ConnectionError("PeekNamedPipe failed")
            if avail.value >= needed:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)

    def _read_exact(self, length: int, timeout: float) -> bytes:
        if self._pipe is not None:
            if not self._wait_pipe_available(length, timeout):
                raise TimeoutError("Timed out waiting for Discord IPC data")
            data = self._pipe.read(length)
            if len(data) < length:
                raise ConnectionError("Incomplete IPC data")
            return data

        assert self._sock is not None
        self._sock.settimeout(timeout)
        buf = bytearray()
        while len(buf) < length:
            chunk = self._sock.recv(length - len(buf))
            if not chunk:
                raise ConnectionError("Discord closed IPC socket")
            buf.extend(chunk)
        return bytes(buf)

    def _read(self, timeout: float = 3.0) -> tuple[int, dict[str, Any]]:
        header = self._read_exact(8, timeout)
        op, length = struct.unpack("<II", header)
        if length == 0:
            return op, {}
        raw = self._read_exact(length, timeout)
        if op == _OP_PING:
            self._send(_OP_PONG, {})
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError:
            data = {}
        return op, data if isinstance(data, dict) else {}


_REASONING_TOKENS = {
    "high",
    "medium",
    "med",
    "low",
    "minimal",
    "none",
    "thinking",
    "xhigh",
    "max",
}


def _format_model(model: str) -> str:
    raw = model.strip()
    if not raw or raw.lower() == "auto":
        return ""

    parts = [p for p in raw.replace("_", "-").split("-") if p]
    is_gemini = bool(parts and parts[0].lower() == "gemini")
    if is_gemini:
        parts = parts[1:]

    while parts and parts[-1].lower() in _REASONING_TOKENS:
        parts.pop()

    if is_gemini:
        named = [p for p in parts if not p.replace(".", "", 1).isdigit()]
        if named:
            parts = named

    if not parts:
        return ""
    return " ".join(p.capitalize() for p in parts)


_MODEL_ICON_URLS = (
    ("gemini", "https://raw.githubusercontent.com/lobehub/lobe-icons/master/packages/static-png/dark/gemini-color.png"),
    ("claude", "https://raw.githubusercontent.com/lobehub/lobe-icons/master/packages/static-png/dark/claude-color.png"),
    ("gpt", "https://raw.githubusercontent.com/lobehub/lobe-icons/master/packages/static-png/dark/openai.png"),
    ("o1", "https://raw.githubusercontent.com/lobehub/lobe-icons/master/packages/static-png/dark/openai.png"),
    ("o3", "https://raw.githubusercontent.com/lobehub/lobe-icons/master/packages/static-png/dark/openai.png"),
    ("o4", "https://raw.githubusercontent.com/lobehub/lobe-icons/master/packages/static-png/dark/openai.png"),
)


def _resolve_small_image(cfg_value: str, raw_model: str) -> str:
    val = cfg_value.strip()
    if not val:
        return ""
    if val.lower() != "auto":
        return val
    lower = raw_model.strip().lower()
    if not lower or lower == "auto":
        return ""
    for prefix, url in _MODEL_ICON_URLS:
        if prefix in lower:
            return url
    return _MODEL_ICON_URLS[0][1]


def _build_activity(cfg: dict[str, Any], state: dict[str, Any] | None) -> dict[str, Any]:
    lang = "en" if str(cfg.get("lang", "ru")).lower() == "en" else "ru"
    now = int(time.time())
    idle_label = "Idle" if lang == "en" else "Ожидает задачу"
    no_model_label = "Antigravity 2.0"

    if not state:
        state = {
            "status": "idle",
            "action": idle_label,
            "workspace": "",
            "model": "",
            "session_start": now,
            "updated_at": now,
        }

    idle_timeout = int(cfg.get("idle_timeout_seconds", 300) or 300)
    updated_at = int(state.get("updated_at") or now)
    action = str(state.get("action") or idle_label)
    if state.get("status") != "idle" and (now - updated_at) > idle_timeout:
        action = idle_label

    model_str = _format_model(str(state.get("model") or ""))
    workspace = str(state.get("workspace") or "").strip()

    if cfg.get("show_model", True) and model_str:
        details = model_str
    elif cfg.get("show_workspace", False) and workspace:
        details = f"📁 {workspace}"
    else:
        details = no_model_label

    if cfg.get("show_workspace", False) and workspace and details != f"📁 {workspace}":
        details = f"{details} • {workspace}"

    state_line = action if (cfg.get("show_tool", True) and action) else idle_label

    session_start = int(state.get("session_start") or now)
    activity: dict[str, Any] = {
        "details": details[:128],
        "state": state_line[:128],
        "timestamps": {"start": session_start},
    }

    assets: dict[str, str] = {}
    large_image = str(cfg.get("large_image") or "").strip()
    large_text = str(cfg.get("large_text") or "Antigravity 2.0").strip()
    small_image = _resolve_small_image(
        str(cfg.get("small_image") or ""),
        str(state.get("model") or ""),
    )
    if large_image:
        assets["large_image"] = large_image
        if large_text:
            assets["large_text"] = large_text[:128]
    if small_image:
        assets["small_image"] = small_image
        prompts_count = int(state.get("prompts_count") or 0)
        actions_count = int(state.get("actions_count") or 0)
        if lang == "en":
            small_text = (
                f"Prompts: {prompts_count} • Actions: {actions_count}"
                if (prompts_count or actions_count)
                else "Session active"
            )
        else:
            small_text = (
                f"Запросов: {prompts_count} • Действий: {actions_count}"
                if (prompts_count or actions_count)
                else "Сессия активна"
            )
        assets["small_text"] = small_text[:128]
    if assets:
        activity["assets"] = assets

    return activity


def _run_test() -> int:
    cfg = load_config()
    cid = str(cfg.get("client_id") or "").strip()
    if not is_valid_client_id(cid):
        print(f"ERROR: Укажите корректный Discord Application ID в {CONFIG_PATH}")
        return 1
    client = DiscordIPCClient(cid)
    try:
        client.connect()
        print("OK: Подключение к Discord IPC установлено.")
        activity = _build_activity(
            cfg,
            {
                "status": "thinking",
                "action": "Тест Discord RPC" if cfg.get("lang", "ru") == "ru" else "Testing Discord RPC",
                "workspace": "Antigravity 2.0",
                "model": "",
                "session_start": int(time.time()),
                "updated_at": int(time.time()),
            },
        )
        client.set_activity(activity)
        print("OK: Статус отправлен в Discord! Проверьте свой профиль (держится 5 секунд)...")
        time.sleep(5)
        client.set_activity(None)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 1
    finally:
        client.close()


def _acquire_single_instance_lock() -> Any:
    if IS_WINDOWS:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
        if not handle:
            return None
        if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return None
        return handle

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_file = LOCK_PATH.open("w", encoding="utf-8")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock_file.close()
        return None
    return lock_file


def _release_single_instance_lock(lock_handle: Any) -> None:
    if lock_handle is None:
        return
    if IS_WINDOWS:
        ctypes.windll.kernel32.CloseHandle(lock_handle)
        return
    try:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        lock_handle.close()
    except OSError:
        pass


def _run_daemon() -> int:
    lock_handle = _acquire_single_instance_lock()
    if lock_handle is None:
        return 0

    atomic_write_json(PID_PATH, {"pid": os.getpid(), "started_at": int(time.time())})
    _log(f"Daemon started (pid={os.getpid()})")

    client: DiscordIPCClient | None = None
    last_payload_json = ""
    last_sent_at = 0.0
    last_client_id = ""

    try:
        while True:
            if not is_antigravity_running():
                _log("Antigravity is no longer running; exiting daemon.")
                break

            cfg = load_config()
            cid = str(cfg.get("client_id") or "").strip()
            if not is_valid_client_id(cid):
                if client is not None:
                    client.close()
                    client = None
                time.sleep(5)
                continue

            if client is None or cid != last_client_id:
                if client is not None:
                    client.close()
                client = DiscordIPCClient(cid)
                last_client_id = cid
                last_payload_json = ""

            if not client.connected:
                try:
                    client.connect()
                    _log("Connected to Discord IPC.")
                    last_payload_json = ""
                except Exception as exc:
                    _log(f"Waiting for Discord IPC: {exc}")
                    time.sleep(5)
                    continue

            state = read_json(STATE_PATH)
            activity = _build_activity(cfg, state)
            payload_json = json.dumps(activity, sort_keys=True, ensure_ascii=False)
            now = time.monotonic()

            if payload_json != last_payload_json or (now - last_sent_at) >= 60.0:
                try:
                    client.set_activity(activity)
                    last_payload_json = payload_json
                    last_sent_at = now
                except Exception as exc:
                    _log(f"Lost Discord IPC connection: {exc}")
                    client.close()
                    last_payload_json = ""

            time.sleep(2)
    finally:
        if client is not None:
            try:
                if client.connected:
                    client.set_activity(None)
            except Exception:
                pass
            client.close()
        try:
            PID_PATH.unlink(missing_ok=True)
        except OSError:
            pass
        _release_single_instance_lock(lock_handle)

    return 0


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.exit(_run_test())
    sys.exit(_run_daemon())
