<#
.SYNOPSIS
  Modular installer for Antigravity PowerSuite on Windows.
.EXAMPLE
  .\install.ps1                                          # Installs quota-guard only (safe default)
  .\install.ps1 -Modules quota-guard,shutdown-telegram   # Installs quota-guard + shutdown-telegram
  .\install.ps1 -Modules all -WithTelegramConfig         # Installs all 3 modules + creates config template
#>
[CmdletBinding()]
param(
    [ValidateSet("quota-guard", "shutdown-telegram", "lazy-graphify", "all")]
    [string[]]$Modules = @("quota-guard"),
    [switch]$WithTelegramConfig
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PluginDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\antigravity-powersuite"

$enableAll = $Modules -contains "all"
$useQuota = $enableAll -or ($Modules -contains "quota-guard")
$useShutdown = $enableAll -or ($Modules -contains "shutdown-telegram")
$useGraphify = $enableAll -or ($Modules -contains "lazy-graphify")

# Resolve Python binaries (prefer pythonw.exe for quota-guard so no console window flashes)
$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pyCmd) {
    Write-Error "Python 3.10+ not found in PATH. Install Python first."
    exit 1
}
$pyExe = $pyCmd.Source
$pywCandidate = Join-Path (Split-Path $pyExe) "pythonw.exe"
$pywExe = if (Test-Path $pywCandidate) { $pywCandidate } else { $pyExe }

Write-Host "Installing Antigravity PowerSuite to $PluginDir ..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $PluginDir | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $PluginDir "hooks") | Out-Null

Copy-Item (Join-Path $RepoRoot "plugin.json") (Join-Path $PluginDir "plugin.json") -Force

$hooksObj = [ordered]@{}

if ($useQuota) {
    Copy-Item (Join-Path $RepoRoot "hooks\quota_guard_hook.py") (Join-Path $PluginDir "hooks\quota_guard_hook.py") -Force
    $hooksObj["quota-guard"] = @{
        PreInvocation = @(
            @{
                type    = "command"
                command = "`"$pywExe`" hooks/quota_guard_hook.py"
                timeout = 12
            }
        )
    }
    Write-Host "  [+] Enabled: quota-guard" -ForegroundColor Green
}

if ($useShutdown) {
    Copy-Item (Join-Path $RepoRoot "hooks\shutdown_telegram_hook.py") (Join-Path $PluginDir "hooks\shutdown_telegram_hook.py") -Force
    Copy-Item (Join-Path $RepoRoot "hooks\shutdown_telegram_config.example.json") (Join-Path $PluginDir "hooks\shutdown_telegram_config.example.json") -Force
    $hooksObj["shutdown-telegram"] = @{
        PreToolUse = @(
            @{
                matcher = "run_command"
                hooks   = @(
                    @{
                        type    = "command"
                        command = "`"$pyExe`" hooks/shutdown_telegram_hook.py"
                        timeout = 15
                    }
                )
            }
        )
        Stop = @(
            @{
                type    = "command"
                command = "`"$pyExe`" hooks/shutdown_telegram_hook.py"
                timeout = 60
            }
        )
    }
    $cfgDst = Join-Path $PluginDir "hooks\shutdown_telegram_config.json"
    if ($WithTelegramConfig -and -not (Test-Path $cfgDst)) {
        Copy-Item (Join-Path $PluginDir "hooks\shutdown_telegram_config.example.json") $cfgDst
        Write-Host "  [!] Created $cfgDst — add your Telegram bot_token & allowed_chat_ids." -ForegroundColor Yellow
    }
    Write-Host "  [+] Enabled: shutdown-telegram" -ForegroundColor Green
}

if ($useGraphify) {
    New-Item -ItemType Directory -Force -Path (Join-Path $PluginDir "scripts") | Out-Null
    New-Item -ItemType Directory -Force -Path (Join-Path $PluginDir "rules") | Out-Null
    Copy-Item (Join-Path $RepoRoot "scripts\lazy-graphify.ps1") (Join-Path $PluginDir "scripts\lazy-graphify.ps1") -Force
    Copy-Item (Join-Path $RepoRoot "rules\AGENTS.md") (Join-Path $PluginDir "rules\AGENTS.md") -Force
    Write-Host "  [+] Enabled: lazy-graphify (requires upstream 'graphifyy': pip install graphifyy)" -ForegroundColor Green
}

$hooksJson = $hooksObj | ConvertTo-Json -Depth 8
$enc = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllText((Join-Path $PluginDir "hooks.json"), $hooksJson, $enc)

Write-Host "Done! Restart Antigravity to activate the installed modules." -ForegroundColor Cyan
