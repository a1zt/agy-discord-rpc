<#
.SYNOPSIS
    Installs the Antigravity Discord RPC plugin on Windows.
#>
[CmdletBinding()]
param(
    [string]$ClientId = ""
)

$ErrorActionPreference = "Stop"

$repoDir = $PSScriptRoot
$geminiCfgDir = Join-Path $env:USERPROFILE ".gemini\config"
$pluginDest = Join-Path $geminiCfgDir "plugins\discord-rpc"
$configDest = Join-Path $geminiCfgDir "discord-rpc.json"

New-Item -ItemType Directory -Path (Join-Path $pluginDest "assets") -Force | Out-Null
Copy-Item (Join-Path $repoDir "plugin.json") $pluginDest -Force
Copy-Item (Join-Path $repoDir "hooks.json") $pluginDest -Force
Copy-Item (Join-Path $repoDir "hook.py") $pluginDest -Force
Copy-Item (Join-Path $repoDir "rpc_daemon.py") $pluginDest -Force
Copy-Item (Join-Path $repoDir "rpc_common.py") $pluginDest -Force
Copy-Item (Join-Path $repoDir "README.md") $pluginDest -Force
Copy-Item (Join-Path $repoDir "assets\*") (Join-Path $pluginDest "assets") -Force

if (-not (Test-Path $configDest)) {
    $cfg = Get-Content (Join-Path $repoDir "discord-rpc.example.json") -Raw | ConvertFrom-Json
    if ($ClientId) {
        $cfg.client_id = $ClientId
    }
    $cfg | ConvertTo-Json -Depth 4 | Set-Content -Path $configDest -Encoding UTF8
    Write-Host "Created config at $configDest"
} elseif ($ClientId) {
    $cfg = Get-Content $configDest -Raw | ConvertFrom-Json
    $cfg.client_id = $ClientId
    $cfg | ConvertTo-Json -Depth 4 | Set-Content -Path $configDest -Encoding UTF8
    Write-Host "Updated client_id in $configDest"
}

Write-Host "Installed discord-rpc plugin to $pluginDest"
Write-Host "Run test: python `"$pluginDest\rpc_daemon.py`" --test"
