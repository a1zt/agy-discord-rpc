<#
.SYNOPSIS
    Installs the Antigravity Discord RPC plugin on Windows.
    Supports both local clone execution and `irm ... | iex` remote install.
#>
[CmdletBinding()]
param(
    [string]$ClientId = ""
)

$ErrorActionPreference = "Stop"

$repoDir = $PSScriptRoot
$tempRoot = $null

try {
    if (-not $repoDir -or -not (Test-Path (Join-Path $repoDir "plugin.json"))) {
        $tempRoot = Join-Path $env:TEMP ("agy-discord-rpc-" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $tempRoot -Force | Out-Null
        $zipPath = Join-Path $tempRoot "repo.zip"
        Write-Host "Downloading agy-discord-rpc from GitHub..."
        Invoke-WebRequest -Uri "https://github.com/a1zt/agy-discord-rpc/archive/refs/heads/main.zip" -OutFile $zipPath -UseBasicParsing
        Expand-Archive -Path $zipPath -DestinationPath $tempRoot -Force
        $repoDir = Join-Path $tempRoot "agy-discord-rpc-main"
    }

    $geminiCfgDir = Join-Path $env:USERPROFILE ".gemini\config"
    $pluginDest = Join-Path $geminiCfgDir "plugins\discord-rpc"
    $configDest = Join-Path $geminiCfgDir "discord-rpc.json"

    New-Item -ItemType Directory -Path (Join-Path $pluginDest "assets") -Force | Out-Null
    foreach ($file in @("plugin.json", "hooks.json", "hook.py", "rpc_daemon.py", "rpc_common.py", "README.md")) {
        Copy-Item (Join-Path $repoDir $file) $pluginDest -Force
    }
    Copy-Item (Join-Path $repoDir "assets\*") (Join-Path $pluginDest "assets") -Force

    if (-not (Test-Path $configDest)) {
        $cfg = Get-Content (Join-Path $repoDir "discord-rpc.example.json") -Raw | ConvertFrom-Json
        if ($ClientId) {
            $cfg | Add-Member -NotePropertyName "client_id" -NotePropertyValue $ClientId -Force
        }
        $cfg | ConvertTo-Json -Depth 4 | Set-Content -Path $configDest -Encoding UTF8
        Write-Host "Created config at $configDest"
    } elseif ($ClientId) {
        $cfg = Get-Content $configDest -Raw | ConvertFrom-Json
        $cfg | Add-Member -NotePropertyName "client_id" -NotePropertyValue $ClientId -Force
        $cfg | ConvertTo-Json -Depth 4 | Set-Content -Path $configDest -Encoding UTF8
        Write-Host "Updated client_id in $configDest"
    }

    Write-Host "Installed discord-rpc plugin to $pluginDest"
    Write-Host "Ready to use! Test your Discord connection with:"
    Write-Host "  python `"$pluginDest\rpc_daemon.py`" --test"
} finally {
    if ($tempRoot -and (Test-Path $tempRoot)) {
        Remove-Item $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
