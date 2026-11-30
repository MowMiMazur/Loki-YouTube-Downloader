<#
    Loki — build script.

    Run locally, it builds a DEVELOPMENT executable:
        powershell -ExecutionPolicy Bypass -File build.ps1
        powershell -ExecutionPolicy Bypass -File build.ps1 -NightlyEngine

    The version is read from loki/__init__.py (APP_VERSION) and never changed
    here. A dev build is marked everywhere it shows:
      - file name        exec/Loki-v<version>-dev-<commit>[-dirty].exe
      - in the app       "v<version>-dev+<commit>" badge, "[DEV]" in the title bar
      - file properties  "(DEV build)" description, pre-release flag, commit
    "dirty" means the working tree had uncommitted changes to tracked files.

    Release executables are built only by GitHub Actions
    (.github/workflows/release.yml), which runs this script with -Release.

    -Release       release build (plain version, no dev marks). Refused outside
                   GitHub Actions and on a dirty tree.
    -NightlyEngine bundles the yt-dlp nightly instead of the latest stable.
                   For testing a YouTube-side breakage that only the nightly
                   fixes yet (as in August 2026); releases use the stable.
#>

param(
    [switch]$Release,
    [switch]$NightlyEngine
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$utf8 = [Text.UTF8Encoding]::new($false)

function Write-Step($msg) { Write-Host "`n== $msg ==" -ForegroundColor Cyan }

# git writes to stderr on "not a repository"; under Windows PowerShell 5.1 with
# ErrorActionPreference=Stop that would abort the script, so isolate it.
function Invoke-Git {
    param([Parameter(ValueFromRemainingArguments)][string[]]$GitArgs)
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) { return $null }
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & git @GitArgs 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        return $out
    } catch {
        return $null
    } finally {
        $ErrorActionPreference = $prev
    }
}

# Values for later workflow steps (no-op outside GitHub Actions).
function Set-ActionOutput($name, $value) {
    if ($env:GITHUB_OUTPUT) {
        [IO.File]::AppendAllText($env:GITHUB_OUTPUT, "$name=$value`n", $utf8)
    }
}

# --- channel ---
$channel = if ($Release) { "release" } else { "dev" }
if ($Release -and $env:GITHUB_ACTIONS -ne "true") {
    Write-Error ("Release builds are made by GitHub Actions only: push the tag v<version> " +
                 "(see README). Run build.ps1 without -Release for a dev build.")
}

# --- version from loki/__init__.py ---
$initText = [IO.File]::ReadAllText((Join-Path $PSScriptRoot "loki\__init__.py"), $utf8)
if ($initText -notmatch '(?m)^APP_VERSION\s*=\s*"(\d+\.\d+\.\d+)"') {
    Write-Error "APP_VERSION in loki/__init__.py is missing or not x.y.z."
}
$Version = $Matches[1]

# --- commit / dirty state ---
$commit = Invoke-Git rev-parse --short=7 HEAD
if (-not $commit) { $commit = "nogit" }
$dirty = $false
if ($commit -ne "nogit") {
    $status = Invoke-Git status --porcelain --untracked-files=no
    if ($status) { $dirty = $true }
}
if ($Release -and ($dirty -or $commit -eq "nogit")) {
    Write-Error "A release build needs a clean git checkout (commit=$commit, dirty=$dirty)."
}

if ($Release) {
    $buildId        = $commit
    $displayVersion = $Version
    # <app>-<X.Y.Z>-<platform>.<ext>: the update server (maznet.pl) maps release
    # files to platforms by this name.
    $exeName        = "Loki-$Version-windows-x86_64.exe"
} else {
    $buildId        = if ($dirty) { "$commit.dirty" } else { $commit }
    $displayVersion = "$Version-dev+$buildId"
    $exeName        = "Loki-v$Version-dev-$($buildId.Replace('.', '-')).exe"
}

$color = if ($Release) { "Green" } else { "Yellow" }
Write-Host "Loki build - $channel v$displayVersion" -ForegroundColor $color
if ($dirty) { Write-Host "Working tree has uncommitted changes (marked as .dirty)." -ForegroundColor Yellow }

# --- python check ---
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python not found on PATH."
}

$buildInfo   = Join-Path $PSScriptRoot "loki\_build_info.py"
$versionFile = Join-Path $PSScriptRoot "version_info.txt"
$keepDist    = $false

try {
    # --- dependencies ---
    Write-Step "Installing dependencies"
    python -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Error "pip install (requirements) failed." }

    # The download engine decides whether YouTube serves anything at all, so it
    # is upgraded to the newest stable rather than whatever requirements.txt
    # resolved (or to the nightly with -NightlyEngine, see the header).
    if ($NightlyEngine) {
        if ($Release) { Write-Error "-NightlyEngine is for dev builds; releases bundle the stable yt-dlp." }
        Write-Host "Engine: yt-dlp nightly" -ForegroundColor Yellow
        python -m pip install --disable-pip-version-check --pre --upgrade yt-dlp
    } else {
        Write-Host "Engine: latest stable yt-dlp" -ForegroundColor Yellow
        # --force-reinstall: an installed nightly has a higher version number,
        # so a plain --upgrade would keep it instead of going back to stable.
        python -m pip install --disable-pip-version-check --upgrade --force-reinstall --no-deps yt-dlp
    }
    if ($LASTEXITCODE -ne 0) { Write-Error "pip install (yt-dlp) failed." }
    $engine = python -c "import yt_dlp; print(yt_dlp.version.__version__)"
    Write-Host "Bundling yt-dlp $engine" -ForegroundColor Green

    python -m pip install --disable-pip-version-check -r requirements-build.txt
    if ($LASTEXITCODE -ne 0) { Write-Error "pip install (build tools) failed." }

    # --- build stamp read by loki/__init__.py (removed again in finally) ---
    Write-Step "Stamping build ($channel, $buildId)"
    $stamp = @"
# Generated by build.ps1 for the duration of a build - do not edit or commit.
APP_CHANNEL = "$channel"
APP_BUILD = "$buildId"
"@
    [IO.File]::WriteAllText($buildInfo, $stamp + "`n", $utf8)

    # --- Windows version resource ---
    $p  = $Version.Split('.')
    $vv = "$($p[0]), $($p[1]), $($p[2]), 0"
    if ($Release) {
        $flags       = "0x0"
        $description = "Loki - YouTube Downloader"
        $comments    = "Release build from commit $commit"
    } else {
        $flags       = "0x2"   # VS_FF_PRERELEASE
        $description = "Loki - YouTube Downloader (DEV build)"
        $comments    = "Development build from commit $buildId - not an official release"
    }
    $versionInfo = @"
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=($vv),
    prodvers=($vv),
    mask=0x3f, flags=$flags, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'MAZNET Mateusz Mazur'),
        StringStruct('FileDescription', '$description'),
        StringStruct('FileVersion', '$displayVersion'),
        StringStruct('InternalName', 'Loki'),
        StringStruct('LegalCopyright', '(c) 2026 Mateusz Mazur'),
        StringStruct('OriginalFilename', 'Loki.exe'),
        StringStruct('ProductName', 'Loki'),
        StringStruct('ProductVersion', '$displayVersion'),
        StringStruct('Comments', '$comments')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
    [IO.File]::WriteAllText($versionFile, $versionInfo, $utf8)

    # --- build ---
    Write-Step "Running PyInstaller"
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue build, dist
    python -m PyInstaller --noconfirm --clean Loki.spec
    if ($LASTEXITCODE -ne 0) { Write-Error "PyInstaller build failed." }

    $exe = "dist\Loki.exe"
    if (-not (Test-Path $exe)) { Write-Error "Build output not found: $exe" }

    # --- move exe to exec/ ---
    Write-Step "Moving executable"
    $execDir = Join-Path $PSScriptRoot "exec"
    New-Item -ItemType Directory -Force -Path $execDir | Out-Null
    $target = Join-Path $execDir $exeName
    # Move-Item -Force still refuses an existing target here, so clear it first
    # (rebuilding the same commit must not fail). A running instance holds a
    # lock on its own .exe — say so plainly instead of failing on Remove-Item.
    if (Test-Path $target) {
        $running = Get-Process -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -eq $target }
        if ($running) {
            $keepDist = $true
            Write-Error "$exeName is running (PID $($running.Id -join ', ')). Close it and run the build again; the new build is waiting in dist\Loki.exe."
        }
        Remove-Item -Path $target -Force
    }
    Move-Item -Path $exe -Destination $target -Force

    Set-ActionOutput "exe" $target
    Set-ActionOutput "name" $exeName
    Set-ActionOutput "version" $displayVersion
    Set-ActionOutput "engine" $engine
    if ($env:GITHUB_STEP_SUMMARY) {
        $summary = "### Loki $channel build`n`n| | |`n|---|---|`n| File | ``$exeName`` |`n| Version | ``$displayVersion`` |`n| yt-dlp | ``$engine`` |`n| Commit | ``$commit`` |`n"
        [IO.File]::AppendAllText($env:GITHUB_STEP_SUMMARY, $summary, $utf8)
    }
} finally {
    # --- cleanup: build stamp + PyInstaller junk, even when the build failed ---
    Write-Step "Cleaning up"
    Remove-Item -Force -ErrorAction SilentlyContinue $buildInfo, $versionFile
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue build
    if (-not $keepDist) { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue dist }
    Get-ChildItem -Path $PSScriptRoot -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "`nDone -> $target" -ForegroundColor $color
