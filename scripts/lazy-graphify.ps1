<#
.SYNOPSIS
  Update-proof, resume-capable Autonomous Lazy-Graphify Engine wrapper for Google Antigravity.
#>
[CmdletBinding()]
param(
    [ValidateSet("ensure", "query", "path", "explain", "affected", "status", "self-check")]
    [string]$Action = "ensure",
    [string]$TargetPath = "",
    [string]$Query = "",
    [string]$From = "",
    [string]$To = "",
    [string]$Node = "",
    [int]$Budget = 1500,
    [switch]$Dfs,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$GlobalGraphPath = Join-Path $env:USERPROFILE ".graphify\global-graph.json"
$IgnoredDirs = @("node_modules", ".venv", "venv", "build", "dist", ".git", "graphify-out", "__pycache__", ".next", ".nuxt", "target", "bin", "obj", ".cache")
$CodeExtensions = @(
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".java", ".kt", ".kts", ".scala",
    ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp",
    ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".lua", ".dart", ".zig", ".ex", ".exs", ".ps1", ".sh"
)

function Resolve-GraphifyCommand {
    $cmd = Get-Command graphify -ErrorAction SilentlyContinue
    if ($cmd) {
        return @{ Kind = "exe"; Path = $cmd.Source; Python = (Join-Path (Split-Path $cmd.Source) "python.exe") }
    }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        $uvDir = (uv tool dir 2>$null)
        if ($uvDir) {
            $exe = Join-Path $uvDir.Trim() "graphifyy\Scripts\graphify.exe"
            $py  = Join-Path $uvDir.Trim() "graphifyy\Scripts\python.exe"
            if (Test-Path $exe) { return @{ Kind = "exe"; Path = $exe; Python = $py } }
        }
    }
    if (Get-Command pipx -ErrorAction SilentlyContinue) {
        $venvs = (pipx environment --value PIPX_LOCAL_VENVS 2>$null)
        if ($venvs) {
            $exe = Join-Path $venvs.Trim() "graphifyy\Scripts\graphify.exe"
            $py  = Join-Path $venvs.Trim() "graphifyy\Scripts\python.exe"
            if (Test-Path $exe) { return @{ Kind = "exe"; Path = $exe; Python = $py } }
        }
    }
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pyCmd) {
        & $pyCmd.Source -c "import graphify" 2>$null
        if ($LASTEXITCODE -eq 0) {
            return @{ Kind = "module"; Path = $pyCmd.Source; Python = $pyCmd.Source }
        }
    }
    return $null
}

$script:LastGraphifyExit = 0

function Invoke-Graphify {
    param(
        [hashtable]$Cli,
        [string[]]$CliArgs,
        [switch]$Quiet
    )
    if ($Quiet) {
        if ($Cli.Kind -eq "exe") { & $Cli.Path @CliArgs *> $null }
        else { & $Cli.Path -m graphify @CliArgs *> $null }
    } else {
        if ($Cli.Kind -eq "exe") { & $Cli.Path @CliArgs }
        else { & $Cli.Path -m graphify @CliArgs }
    }
    $script:LastGraphifyExit = $LASTEXITCODE
}

function Test-HasSourceCode {
    param([string]$RootDir)
    if (-not (Test-Path $RootDir -PathType Container)) { return $false }

    $queue = New-Object System.Collections.Generic.Queue[string]
    $queue.Enqueue($RootDir)
    $scannedDirs = 0

    while ($queue.Count -gt 0 -and $scannedDirs -lt 400) {
        $dir = $queue.Dequeue()
        $scannedDirs++
        try {
            foreach ($file in [System.IO.Directory]::EnumerateFiles($dir)) {
                $ext = [System.IO.Path]::GetExtension($file).ToLowerInvariant()
                if ($CodeExtensions -contains $ext) { return $true }
            }
            foreach ($sub in [System.IO.Directory]::EnumerateDirectories($dir)) {
                $name = [System.IO.Path]::GetFileName($sub)
                if ($IgnoredDirs -notcontains $name -and -not $name.StartsWith(".")) {
                    $queue.Enqueue($sub)
                }
            }
        } catch { continue }
    }
    return $false
}

function Get-GraphStats {
    param([string]$GraphFile)
    if (-not (Test-Path $GraphFile)) { return $null }
    try {
        $json = Get-Content -Path $GraphFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $nodes = if ($json.nodes) { @($json.nodes).Count } else { 0 }
        $edges = if ($json.links) { @($json.links).Count } elseif ($json.edges) { @($json.edges).Count } else { 0 }
        $commSet = New-Object System.Collections.Generic.HashSet[string]
        if ($json.nodes) {
            foreach ($n in $json.nodes) {
                if ($null -ne $n.community) { [void]$commSet.Add([string]$n.community) }
            }
        }
        return [PSCustomObject]@{
            Nodes       = $nodes
            Edges       = $edges
            Communities = $commSet.Count
            UpdatedAt   = (Get-Item $GraphFile).LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        }
    } catch { return $null }
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Text)
    $enc = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($Path, $Text, $enc)
}

function Heal-InterruptedState {
    param([string]$OutDir, [string]$PythonPath, [string]$RootDir)
    $healed = $false
    if (-not (Test-Path $OutDir)) { return $false }

    $staleFiles = @(
        ".graphify_detect.json", ".graphify_ast.json", ".graphify_semantic.json",
        ".graphify_extract.json", ".graphify_semantic_new.json", ".graphify_cached.json",
        ".graphify_uncached.txt", ".graphify_old.json", ".needs_update"
    )
    foreach ($sf in $staleFiles) {
        $p = Join-Path $OutDir $sf
        if (Test-Path $p) {
            Remove-Item -Force -ErrorAction SilentlyContinue $p
            $healed = $true
        }
    }
    Get-ChildItem -Path $OutDir -Filter ".graphify_chunk_*.json" -File -ErrorAction SilentlyContinue | ForEach-Object {
        Remove-Item -Force -ErrorAction SilentlyContinue $_.FullName
        $healed = $true
    }
    if ($PythonPath -and (Test-Path $PythonPath)) {
        Write-Utf8NoBom -Path (Join-Path $OutDir ".graphify_python") -Text $PythonPath
    }
    if ($RootDir -and (Test-Path $RootDir)) {
        Write-Utf8NoBom -Path (Join-Path $OutDir ".graphify_root") -Text $RootDir
    }
    return $healed
}

function Resolve-ActiveGraphFile {
    param([string]$RootDir)
    if ($RootDir -and (Test-Path $RootDir)) {
        $localGraph = Join-Path $RootDir "graphify-out\graph.json"
        if (Test-Path $localGraph) {
            return @{ Scope = "project"; Path = $localGraph; Root = $RootDir }
        }
    }
    if (Test-Path $GlobalGraphPath) {
        return @{ Scope = "global"; Path = $GlobalGraphPath; Root = (Split-Path $GlobalGraphPath) }
    }
    return $null
}

$cli = Resolve-GraphifyCommand
if (-not $cli) {
    Write-Output "[GRAPHIFY_STATUS] MISSING_CLI -> attempting auto-install (graphifyy)"
    if (Get-Command uv -ErrorAction SilentlyContinue) { uv tool install --upgrade graphifyy -q }
    elseif (Get-Command pip -ErrorAction SilentlyContinue) { pip install --upgrade graphifyy -q }
    $cli = Resolve-GraphifyCommand
    if (-not $cli) { Write-Error "Graphify CLI could not be found or installed."; exit 1 }
}

$resolvedTarget = if ($TargetPath) {
    if (Test-Path $TargetPath) { (Resolve-Path $TargetPath).Path }
    else { Write-Output "[GRAPHIFY_STATUS] ERROR TargetPath not found: $TargetPath"; exit 1 }
} else { (Get-Location).Path }

switch ($Action) {
    "self-check" {
        Write-Output "[GRAPHIFY_SELF_CHECK] OK"
        Write-Output "CLI: $($cli.Path)"
        Write-Output "GlobalGraphExists: $(Test-Path $GlobalGraphPath)"
        exit 0
    }
    "status" {
        $active = Resolve-ActiveGraphFile -RootDir $resolvedTarget
        if (-not $active) {
            Write-Output "[GRAPHIFY_STATUS] NO_GRAPH (target=$resolvedTarget, global_exists=False)"
            exit 0
        }
        $stats = Get-GraphStats -GraphFile $active.Path
        Write-Output "[GRAPHIFY_STATUS] READY scope=$($active.Scope) path=$($active.Path)"
        if ($stats) {
            Write-Output "Nodes=$($stats.Nodes) Edges=$($stats.Edges) Communities=$($stats.Communities) UpdatedAt=$($stats.UpdatedAt)"
        }
        exit 0
    }
    "ensure" {
        if (-not (Test-HasSourceCode -RootDir $resolvedTarget)) {
            if (Test-Path $GlobalGraphPath) {
                $gStats = Get-GraphStats -GraphFile $GlobalGraphPath
                Write-Output "[GRAPHIFY_STATUS] BYPASS_LOCAL_USE_GLOBAL target=$resolvedTarget global=$GlobalGraphPath"
                if ($gStats) { Write-Output "GlobalGraph: Nodes=$($gStats.Nodes) Edges=$($gStats.Edges) Communities=$($gStats.Communities)" }
            } else {
                Write-Output "[GRAPHIFY_STATUS] BYPASS no_code_files target=$resolvedTarget"
            }
            exit 0
        }

        $outDir = Join-Path $resolvedTarget "graphify-out"
        $graphJson = Join-Path $outDir "graph.json"
        $reportMd  = Join-Path $outDir "GRAPH_REPORT.md"
        $graphHtml = Join-Path $outDir "graph.html"
        $repoTag   = Split-Path $resolvedTarget -Leaf

        $resumed = Heal-InterruptedState -OutDir $outDir -PythonPath $cli.Python -RootDir $resolvedTarget

        Push-Location $resolvedTarget
        try {
            if ((Test-Path $graphJson) -and -not $Force) {
                $mode = if ($resumed) { "RESUMED_UPDATE" } else { "INCREMENTAL_UPDATE" }
                Invoke-Graphify -Cli $cli -CliArgs @("update", ".") -Quiet
                if ($script:LastGraphifyExit -ne 0) {
                    Invoke-Graphify -Cli $cli -CliArgs @("update", "--force", ".") -Quiet
                }
                if ($script:LastGraphifyExit -ne 0) {
                    Invoke-Graphify -Cli $cli -CliArgs @("extract", ".", "--code-only", "--global", "--as", $repoTag) -Quiet
                    $mode = "REBUILT_AFTER_RECOVERY"
                } else {
                    Invoke-Graphify -Cli $cli -CliArgs @("global", "add", $graphJson, "--as", $repoTag) -Quiet
                }
            } else {
                $mode = if ($resumed) { "RESUMED_BUILD" } else { "INITIAL_BUILD" }
                $extractArgs = @("extract", ".", "--code-only", "--global", "--as", $repoTag)
                if ($Force) { $extractArgs += "--force" }
                Invoke-Graphify -Cli $cli -CliArgs $extractArgs -Quiet
                if ($script:LastGraphifyExit -eq 0 -and (Test-Path $graphJson) -and (-not (Test-Path $graphHtml))) {
                    Invoke-Graphify -Cli $cli -CliArgs @("export", "html", "--graph", $graphJson) -Quiet
                }
            }
            $finalExit = $script:LastGraphifyExit
        } finally {
            Pop-Location
        }

        if ($cli.Python -and (Test-Path $outDir)) {
            Write-Utf8NoBom -Path (Join-Path $outDir ".graphify_python") -Text $cli.Python
            Write-Utf8NoBom -Path (Join-Path $outDir ".graphify_root") -Text $resolvedTarget
        }

        $stats = Get-GraphStats -GraphFile $graphJson
        Write-Output "=== GRAPHIFY_PREVIEW ==="
        Write-Output "Mode: $mode"
        Write-Output "Target: $resolvedTarget"
        if ($stats) {
            Write-Output "Stats: $($stats.Nodes) nodes | $($stats.Edges) edges | $($stats.Communities) communities"
            Write-Output "UpdatedAt: $($stats.UpdatedAt)"
        }
        Write-Output "GraphJSON: $graphJson"
        if (Test-Path $reportMd)  { Write-Output "ReportMD: $reportMd" }
        if (Test-Path $graphHtml) { Write-Output "GraphHTML: $graphHtml" }
        Write-Output "GlobalGraph: $GlobalGraphPath"
        exit $finalExit
    }
    "query" {
        if (-not $Query) { Write-Error "Missing -Query parameter"; exit 2 }
        $active = Resolve-ActiveGraphFile -RootDir $resolvedTarget
        if (-not $active) { Write-Output "[GRAPHIFY_STATUS] NO_GRAPH run -Action ensure first"; exit 4 }
        $qArgs = @("query", $Query, "--graph", $active.Path, "--budget", "$Budget")
        if ($Dfs) { $qArgs += "--dfs" }
        Invoke-Graphify -Cli $cli -CliArgs $qArgs
        exit $script:LastGraphifyExit
    }
    "path" {
        if (-not $From -or -not $To) { Write-Error "Missing -From or -To"; exit 2 }
        $active = Resolve-ActiveGraphFile -RootDir $resolvedTarget
        if (-not $active) { Write-Output "[GRAPHIFY_STATUS] NO_GRAPH"; exit 4 }
        Invoke-Graphify -Cli $cli -CliArgs @("path", $From, $To, "--graph", $active.Path)
        exit $script:LastGraphifyExit
    }
    "explain" {
        if (-not $Node) { Write-Error "Missing -Node"; exit 2 }
        $active = Resolve-ActiveGraphFile -RootDir $resolvedTarget
        if (-not $active) { Write-Output "[GRAPHIFY_STATUS] NO_GRAPH"; exit 4 }
        Invoke-Graphify -Cli $cli -CliArgs @("explain", $Node, "--graph", $active.Path)
        exit $script:LastGraphifyExit
    }
    "affected" {
        if (-not $Node) { Write-Error "Missing -Node"; exit 2 }
        $active = Resolve-ActiveGraphFile -RootDir $resolvedTarget
        if (-not $active) { Write-Output "[GRAPHIFY_STATUS] NO_GRAPH"; exit 4 }
        Invoke-Graphify -Cli $cli -CliArgs @("affected", $Node, "--graph", $active.Path)
        exit $script:LastGraphifyExit
    }
}
