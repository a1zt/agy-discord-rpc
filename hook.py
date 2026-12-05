"""Antigravity lifecycle hook script that updates Discord RPC state."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

from rpc_common import (
    IS_WINDOWS,
    PID_PATH,
    STATE_PATH,
    atomic_write_json,
    is_pid_alive,
    is_valid_client_id,
    load_config,
    read_json,
)

# Tool name prefix/exact groups mapped to unified activity categories.
_EDIT_TOOLS = {
    "write_file",
    "edit_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
}
_READ_TOOLS = {
    "read_file",
    "view_file",
    "view_file_outline",
    "view_code_item",
    "grep_search",
    "find_by_name",
    "list_dir",
}
_WEB_TOOLS = {"search_web", "read_url_content"}

_LABELS: dict[str, dict[str, str]] = {
    "ru": {
        "starting": "Начинает сессию",
        "thinking": "Думает...",
        "command": "Выполняет команду",
        "edit": "Пишет код",
        "read": "Изучает код",
        "web": "Ищет в сети",
        "browser": "Работает в браузере",
        "agent": "Управляет агентами",
        "tool": "Использует инструмент",
        "idle": "Ожидает задачу",
    },
    "en": {
        "starting": "Starting session",
        "thinking": "Thinking...",
        "command": "Running command",
        "edit": "Editing code",
        "read": "Reading code",
        "web": "Searching the web",
        "browser": "Using browser",
        "agent": "Orchestrating agents",
        "tool": "Using tool",
        "idle": "Idle",
    },
}


def _categorize_tool(tool_name: str) -> str:
    name = tool_name.lower()
    if name == "run_command" or name == "command_status" or name == "send_command_input":
        return "command"
    if name in _EDIT_TOOLS:
        return "edit"
    if name in _READ_TOOLS:
        return "read"
    if name in _WEB_TOOLS:
        return "web"
    if name.startswith("browser_") or "browser" in name:
        return "browser"
    if name in {"invoke_subagent", "send_message", "swarm", "run_workflow"}:
        return "agent"
    return "tool"


def _extract_workspace(payload: dict[str, Any]) -> str:
    paths = payload.get("workspacePaths") or []
    if isinstance(paths, list) and paths:
        first = str(paths[0]).strip()
        if first:
            return Path(first).name or first
    cwd = str(payload.get("cwd") or "").strip()
    if cwd:
        return Path(cwd).name or cwd
    return ""


def _extract_file_hint(tool_call: dict[str, Any]) -> str:
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return ""
    for key in ("Path", "TargetFile", "AbsolutePath", "file_path", "path"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return Path(val.strip()).name
    return ""


def _daemon_is_running() -> bool:
    data = read_json(PID_PATH)
    if not data:
        return False
    pid = data.get("pid")
    return isinstance(pid, int) and is_pid_alive(pid)


def _start_daemon_detached() -> None:
    daemon_script = Path(__file__).resolve().with_name("rpc_daemon.py")
    if not daemon_script.exists():
        return
    if IS_WINDOWS:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pyw if pyw.exists() else sys.executable)
        creation_flags = (
            subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.CREATE_NO_WINDOW
        )
        subprocess.Popen(
            [exe, str(daemon_script)],
            cwd=str(daemon_script.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
            close_fds=True,
        )
        return

    subprocess.Popen(
        [sys.executable, str(daemon_script)],
        cwd=str(daemon_script.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )


def _build_status(payload: dict[str, Any], cfg: dict[str, Any]) -> tuple[str, str]:
    lang = "en" if str(cfg.get("lang", "ru")).lower() == "en" else "ru"
    labels = _LABELS[lang]
    event = str(payload.get("hookEventName") or "")

    if event == "SessionStart":
        return "starting", labels["starting"]
    if event == "PreInvocation":
        return "thinking", labels["thinking"]
    if event == "Stop":
        return "idle", labels["idle"]
    if event == "PostToolUse":
        tool_call = payload.get("toolCall") or {}
        tool_name = str(tool_call.get("name") or "")
        cat = _categorize_tool(tool_name)
        action = labels[cat]
        if cfg.get("show_file"):
            fname = _extract_file_hint(tool_call)
            if fname:
                action = f"{action}: {fname}"
        return "tool", action
    return "idle", labels["idle"]


def main() -> None:
    cfg = load_config()
    if not is_valid_client_id(cfg.get("client_id")):
        return

    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    now = int(time.time())
    prev = read_json(STATE_PATH) or {}
    session_start = prev.get("session_start")
    is_new_session = (
        not isinstance(session_start, int) or (now - int(prev.get("updated_at", 0))) > 7200
    )
    if is_new_session:
        session_start = now
        prompts_count = 0
        actions_count = 0
        last_prompt_hash = ""
    else:
        prompts_count = int(prev.get("prompts_count") or 0)
        actions_count = int(prev.get("actions_count") or 0)
        last_prompt_hash = str(prev.get("last_prompt_hash") or "")

    event = str(payload.get("hookEventName") or "")
    conv_id = str(payload.get("conversationId") or "")
    user_input = str(payload.get("lastUserInput") or "").strip()
    if user_input:
        prompt_hash = hashlib.sha256(f"{conv_id}:{user_input}".encode("utf-8")).hexdigest()[:16]
        if prompt_hash != last_prompt_hash:
            prompts_count += 1
            last_prompt_hash = prompt_hash
    elif event == "PreInvocation" and prompts_count == 0:
        prompts_count = 1

    if event == "PostToolUse":
        actions_count += 1

    status_kind, action_text = _build_status(payload, cfg)
    workspace = _extract_workspace(payload)
    model_name = str(payload.get("modelName") or "").strip()

    state = {
        "status": status_kind,
        "action": action_text,
        "workspace": workspace,
        "model": model_name,
        "prompts_count": prompts_count,
        "actions_count": actions_count,
        "last_prompt_hash": last_prompt_hash,
        "session_start": session_start,
        "updated_at": now,
    }
    atomic_write_json(STATE_PATH, state)

    if not _daemon_is_running():
        _start_daemon_detached()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    # Never interfere with Antigravity execution; always return empty JSON.
    sys.stdout.write("{}\n")
    sys.stdout.flush()
