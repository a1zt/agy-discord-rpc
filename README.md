# agy-discord-rpc

Zero-dependency **Discord Rich Presence** plugin for **Google Antigravity 2.0** (Windows).

Uses Antigravity lifecycle hooks (`SessionStart`, `PreInvocation`, `PostToolUse`, `Stop`) and a lightweight pure-Python background daemon (`pythonw.exe`) talking directly to Discord's local IPC named pipe (`\\.\pipe\discord-ipc-0`).

## Features

- **Zero external dependencies** — Python 3 standard library only (no `pip install` needed).
- **Live agent status** — shows whether Antigravity is thinking, reading code, editing files, running commands, searching the web, browsing, or idle.
- **Clean model display** — formats active model names cleanly (e.g. `gemini-4-hydrogen-high` → `Hydrogen`, `gemini-3-flash-low` → `Flash`).
- **Model family badge + session counters** — displays a small model badge (`Gemini`, `Claude`, `OpenAI`) with hover stats (`Prompts: X • Actions: Y`).
- **Automatic lifecycle** — starts silently in the background when Antigravity runs a turn and exits cleanly when `Antigravity.exe` closes.
- **Live config reload** — edits to `~/.gemini/config/discord-rpc.json` take effect within seconds without restarting.

## Requirements

- Windows with **Python 3** (`python` and `pythonw` available)
- **Antigravity 2.0** desktop app
- **Discord Desktop** app with **User Settings → Activity Privacy → Share your detected activities with others** enabled

## Installation

### 1. Create a Discord Application

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application** (name it `Antigravity`).
2. Copy your **Application ID** from **General Information**.
3. Open **Rich Presence → Art Assets** → **Add Image(s)**, upload [`assets/antigravity-icon.png`](assets/antigravity-icon.png), name it **`antigravity`**, and click **Save Changes**.

### 2. Install the Plugin

Clone the repository and run the installer script:

```powershell
git clone https://github.com/a1zt/agy-discord-rpc.git
cd agy-discord-rpc
.\install.ps1 -ClientId "YOUR_DISCORD_APPLICATION_ID"
```

Or copy the files manually into `%USERPROFILE%\.gemini\config\plugins\discord-rpc\` and copy `discord-rpc.example.json` to `%USERPROFILE%\.gemini\config\discord-rpc.json`.

### 3. Test the Connection

```powershell
python "$env:USERPROFILE\.gemini\config\plugins\discord-rpc\rpc_daemon.py" --test
```

## Configuration (`~/.gemini/config/discord-rpc.json`)

| Key | Default | Description |
| :--- | :--- | :--- |
| `client_id` | `"YOUR_DISCORD_APPLICATION_ID"` | Your Discord Application ID |
| `lang` | `"en"` | Status language: `"en"` or `"ru"` |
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
