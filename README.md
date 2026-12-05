<div align="center">

# agy-discord-rpc

**Zero-dependency Discord Rich Presence plugin for Google Antigravity 2.0**

![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-5865F2?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.8%2B%20(Stdlib%20Only)-3776AB?style=flat-square&logo=python&logoColor=white)
![Antigravity](https://img.shields.io/badge/Antigravity-2.0-00B4D8?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

<br />

<img src="assets/preview.png" alt="Antigravity Discord Rich Presence Preview" width="320" />

</div>

---

Uses Antigravity lifecycle hooks (`SessionStart`, `PreInvocation`, `PostToolUse`, `Stop`) and a lightweight pure-Python background daemon talking directly to Discord's local IPC (`\\.\pipe\discord-ipc-*` on Windows, Unix domain sockets on macOS & Linux — including Flatpak/Snap Discord on Linux).

## Features

- **Zero external dependencies** — Python 3 standard library only (no `pip install` needed).
- **Cross-platform** — works natively on **Windows**, **macOS**, and **Linux**.
- **Live agent status** — shows whether Antigravity is thinking, reading code, editing files, running commands, searching the web, browsing, or idle.
- **Clean model display** — formats active model names cleanly (e.g. `gemini-4-hydrogen-high` → `Hydrogen`, `gemini-3-flash-low` → `Flash`).
- **Model family badge + session counters** — displays a small model badge (`Gemini`, `Claude`, `OpenAI`) with hover stats (`Prompts: X • Actions: Y`).
- **Automatic lifecycle** — starts silently in the background when Antigravity runs a turn and exits cleanly when Antigravity closes.
- **Live config reload** — edits to `~/.gemini/config/discord-rpc.json` take effect within seconds without restarting.

## Requirements

- **Python 3.8+** (`python` on Windows, `python3` on macOS/Linux)
- **Antigravity 2.0** desktop app
- **Discord Desktop** app with **User Settings → Activity Privacy → Share your detected activities with others** enabled

## Installation

### 1. Create a Discord Application

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application** (name it `Antigravity`).
2. Copy your **Application ID** from **General Information**.
3. Open **Rich Presence → Art Assets** → **Add Image(s)**, upload [`assets/antigravity-icon.png`](assets/antigravity-icon.png), name it **`antigravity`**, and click **Save Changes**.

### 2. Install the Plugin

#### Windows (PowerShell one-liner)

```powershell
irm https://raw.githubusercontent.com/a1zt/agy-discord-rpc/main/install.ps1 | iex
```

Or from a local clone with your Application ID:

```powershell
git clone https://github.com/a1zt/agy-discord-rpc.git
cd agy-discord-rpc
powershell -ExecutionPolicy Bypass -File .\install.ps1 -ClientId "YOUR_DISCORD_APPLICATION_ID"
```

#### macOS & Linux (one-liner)

```bash
curl -fsSL https://raw.githubusercontent.com/a1zt/agy-discord-rpc/main/install.sh | bash
```

Or pass your Application ID directly:

```bash
curl -fsSL https://raw.githubusercontent.com/a1zt/agy-discord-rpc/main/install.sh | bash -s -- "YOUR_DISCORD_APPLICATION_ID"
```

### 3. Configure & Test

If you didn't pass your Application ID to the installer, put it into `~/.gemini/config/discord-rpc.json` (`"client_id"`), then test the connection:

**Windows:**
```powershell
python "$env:USERPROFILE\.gemini\config\plugins\discord-rpc\rpc_daemon.py" --test
```

**macOS / Linux:**
```bash
python3 "$HOME/.gemini/config/plugins/discord-rpc/rpc_daemon.py" --test
```

## Configuration (`~/.gemini/config/discord-rpc.json`)

| Key | Default | Description |
| :--- | :--- | :--- |
| `client_id` | `"YOUR_DISCORD_APPLICATION_ID"` | Your Discord Application ID |
| `lang` | `"ru"` / `"en"` | Status language (`"en"` or `"ru"`) |
| `large_image` | `"antigravity"` | Art Asset key (or HTTPS URL) for the main icon |
| `large_text` | `"Antigravity 2.0"` | Hover tooltip on the main icon |
| `small_image` | `"auto"` | `"auto"` (auto-detects Gemini/Claude/OpenAI), custom asset key/URL, or `""` to hide |
| `show_workspace` | `false` | Append active workspace folder name to the model line |
| `show_model` | `true` | Show formatted active model name |
| `show_tool` | `true` | Show current agent action |
| `show_file` | `false` | Include edited/read filename in the status line |
| `idle_timeout_seconds` | `300` | Seconds before switching to idle if no new hook events arrive |

## License

[MIT](LICENSE)
