<#
.SYNOPSIS
  Installs Antigravity PowerSuite into ~/.gemini/config/plugins/antigravity-powersuite
#>
[CmdletBinding()]
param(
    [switch]$WithTelegramConfig
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PluginDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\antigravity-powersuite"

Write-Host "Installing Antigravity PowerSuite to $PluginDir ..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $PluginDir | Out-Null

foreach ($item in @("plugin.json", "hooks.json", "hooks", "scripts", "rules")) {
    $src = Join-Path $RepoRoot $item
    $dst = Join-Path $PluginDir $item
    if (Test-Path $src) {
        Copy-Item -Path $src -Destination $dst -Recurse -Force
    }
}

$cfgDst = Join-Path $PluginDir "hooks\shutdown_telegram_config.json"
$cfgEx  = Join-Path $PluginDir "hooks\shutdown_telegram_config.example.json"
if ($WithTelegramConfig -and -not (Test-Path $cfgDst) -and (Test-Path $cfgEx)) {
    Copy-Item -Path $cfgEx -Destination $cfgDst
    Write-Host "Created $cfgDst — edit it with your Telegram bot_token & allowed_chat_ids." -ForegroundColor Yellow
}

Write-Host "Done! Restart Antigravity (or reload plugins) to activate." -ForegroundColor Green
