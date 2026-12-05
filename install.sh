#!/usr/bin/env bash
set -euo pipefail

CLIENT_ID="${1:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
TMP_DIR=""

cleanup() {
  if [[ -n "$TMP_DIR" && -d "$TMP_DIR" ]]; then
    rm -rf "$TMP_DIR"
  fi
}
trap cleanup EXIT

if [[ -n "$SCRIPT_DIR" && -f "$SCRIPT_DIR/plugin.json" ]]; then
  SRC_DIR="$SCRIPT_DIR"
else
  TMP_DIR="$(mktemp -d)"
  echo "Downloading agy-discord-rpc from GitHub..."
  curl -fsSL "https://github.com/a1zt/agy-discord-rpc/archive/refs/heads/main.tar.gz" | tar -xz -C "$TMP_DIR"
  SRC_DIR="$TMP_DIR/agy-discord-rpc-main"
fi

if command -v python3 >/dev/null 2>&1; then
  PY_BIN="python3"
elif command -v python >/dev/null 2>&1; then
  PY_BIN="python"
else
  echo "Error: python3 or python is required." >&2
  exit 1
fi

GEMINI_CFG_DIR="$HOME/.gemini/config"
PLUGIN_DEST="$GEMINI_CFG_DIR/plugins/discord-rpc"
CONFIG_DEST="$GEMINI_CFG_DIR/discord-rpc.json"

mkdir -p "$PLUGIN_DEST/assets"
cp "$SRC_DIR/plugin.json" "$SRC_DIR/hook.py" "$SRC_DIR/rpc_daemon.py" "$SRC_DIR/rpc_common.py" "$SRC_DIR/README.md" "$PLUGIN_DEST/"
cp -R "$SRC_DIR/assets/"* "$PLUGIN_DEST/assets/"

# Use detected Python executable in hooks.json on macOS/Linux.
"$PY_BIN" - "$SRC_DIR/hooks.json" "$PLUGIN_DEST/hooks.json" "$PY_BIN" <<'PY'
import sys
src, dst, py_bin = sys.argv[1], sys.argv[2], sys.argv[3]
with open(src, "r", encoding="utf-8") as fh:
    text = fh.read()
text = text.replace('"python hook.py"', f'"{py_bin} hook.py"')
with open(dst, "w", encoding="utf-8") as fh:
    fh.write(text)
PY

if [[ ! -f "$CONFIG_DEST" ]]; then
  "$PY_BIN" - "$SRC_DIR/discord-rpc.example.json" "$CONFIG_DEST" "$CLIENT_ID" <<'PY'
import json, sys
src, dst, cid = sys.argv[1], sys.argv[2], sys.argv[3]
with open(src, "r", encoding="utf-8") as fh:
    cfg = json.load(fh)
if cid:
    cfg["client_id"] = cid
with open(dst, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
PY
  echo "Created config at $CONFIG_DEST"
elif [[ -n "$CLIENT_ID" ]]; then
  "$PY_BIN" - "$CONFIG_DEST" "$CLIENT_ID" <<'PY'
import json, sys
path, cid = sys.argv[1], sys.argv[2]
with open(path, "r", encoding="utf-8") as fh:
    cfg = json.load(fh)
cfg["client_id"] = cid
with open(path, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh, indent=2, ensure_ascii=False)
    fh.write("\n")
PY
  echo "Updated client_id in $CONFIG_DEST"
fi

echo "Installed discord-rpc plugin to $PLUGIN_DEST"
echo "Test connection with:"
echo "  $PY_BIN \"$PLUGIN_DEST/rpc_daemon.py\" --test"
