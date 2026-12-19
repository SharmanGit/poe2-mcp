<#
.SYNOPSIS
    One-click setup for poe2-mcp (SharmanGit fork) on Windows.
    Auto-detects Path of Building (PoE2), creates .venv, installs editable package,
    and prints ready-to-use MCP config for Antigravity / Claude Desktop / Cursor.
#>
param(
    [string]$PoBPath = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

Write-Host "=== poe2-mcp setup ===" -ForegroundColor Cyan

# 1. Check Python
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python not found in PATH. Install Python 3.9+ (3.12 recommended) and try again."
}
$pyVer = (python --version) 2>&1
Write-Host "[OK] Found $pyVer" -ForegroundColor Green

# 2. Auto-detect Path of Building (PoE2)
if (-not $PoBPath) {
    $candidates = @(
        "$env:APPDATA\Path of Building Community (PoE2)",
        "$env:LOCALAPPDATA\Programs\Path of Building Community (PoE2)",
        "$env:USERPROFILE\PathOfBuilding-PoE2"
    )
    foreach ($c in $candidates) {
        if (Test-Path (Join-Path $c "Launch.lua")) {
            $PoBPath = $c
            break
        }
    }
}

if ($PoBPath -and (Test-Path (Join-Path $PoBPath "Launch.lua"))) {
    Write-Host "[OK] Found PoB (PoE2): $PoBPath" -ForegroundColor Green
} else {
    Write-Warning "Path of Building (PoE2) was not auto-detected. Pass -PoBPath '<path>' if installed in a custom location."
}

# 3. Create .venv & install editable package
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvExe = Join-Path $VenvDir "Scripts\poe2-mcp.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "[..] Creating virtual environment (.venv)..." -ForegroundColor Yellow
    python -m venv $VenvDir
}

Write-Host "[..] Installing poe2-mcp in editable mode..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip | Out-Null
& $VenvPython -m pip install -e .

if (-not (Test-Path $VenvExe)) {
    throw "Expected console script not found at $VenvExe"
}
Write-Host "[OK] Installed: $VenvExe" -ForegroundColor Green

# 4. Print ready-to-use MCP config
$cfgObj = [ordered]@{
    mcpServers = [ordered]@{
        "poe2-optimizer" = [ordered]@{
            command = $VenvExe
            args    = @()
            env     = [ordered]@{
                PYTHONUTF8 = "1"
                POB_PATH   = $PoBPath
            }
        }
    }
}
$cfgJson = $cfgObj | ConvertTo-Json -Depth 6

Write-Host "`n=== MCP Config (copy to mcp_config.json / claude_desktop_config.json) ===" -ForegroundColor Cyan
Write-Host $cfgJson
Write-Host "`nDone! Headless PoB auto-starts on demand (no need to keep PoB window open)." -ForegroundColor Green
