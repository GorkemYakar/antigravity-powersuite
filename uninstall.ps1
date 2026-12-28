<#
.SYNOPSIS
  Uninstalls Antigravity PowerSuite from ~/.gemini/config/plugins/antigravity-powersuite
.PARAMETER KeepConfig
  If set, backs up shutdown_telegram_config.json to ~/.gemini/config/ before removing the plugin.
#>
[CmdletBinding()]
param(
    [switch]$KeepConfig
)

$ErrorActionPreference = "Stop"
$PluginDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\antigravity-powersuite"

if (-not (Test-Path $PluginDir)) {
    Write-Host "Antigravity PowerSuite is not installed at $PluginDir." -ForegroundColor Yellow
    exit 0
}

if ($KeepConfig) {
    $cfg = Join-Path $PluginDir "hooks\shutdown_telegram_config.json"
    if (Test-Path $cfg) {
        $backup = Join-Path $env:USERPROFILE ".gemini\config\shutdown_telegram_config.backup.json"
        Copy-Item -Path $cfg -Destination $backup -Force
        Write-Host "Backed up Telegram config to $backup" -ForegroundColor Cyan
    }
}

Remove-Item -Path $PluginDir -Recurse -Force
Write-Host "Removed $PluginDir. Restart Antigravity to apply." -ForegroundColor Green
