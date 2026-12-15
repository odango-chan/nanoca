#requires -Version 5.1
<#
.SYNOPSIS
    Build the patched Nanobot upstream wheel from a fresh pinned checkout.

.DESCRIPTION
    Lock-driven: reads upstream/nanobot.lock for the upstream repository/tag/commit,
    the ordered patch series, the local version and the expected wheel filename.
    For each patch it runs `git apply --check` then `git apply` on a fresh checkout
    outside the repository, rewrites the temporary pyproject.toml version to the
    lock's local version, builds the wheel with NANOBOT_SKIP_WEBUI_BUILD=1, verifies
    the wheel filename and METADATA version, copies the wheel to <build-root>/dist,
    and writes a build manifest and raw logs under <build-root>.

    The build Python, uv, Hatchling and the rest of the build environment are
    taken from [toolchain] in upstream/nanobot.lock and verified before building;
    NANOCA_BUILD_PYTHON, if set, must equal [toolchain].python.

.PARAMETER LockPath
    Path to upstream/nanobot.lock. Defaults to NANOCA_LOCK or <repo>/upstream/nanobot.lock.

.PARAMETER BuildRoot
    Build root outside the repository. Defaults to NANOCA_BUILD_ROOT or %TEMP%\nanoca-build.

.PARAMETER Python
    Python >= 3.11 executable used to read the lock and rewrite/verify metadata.

.PARAMETER CopyToRepoDist
    Also copy the wheel into <repo>/dist (or NANOCA_REPO_DIST).

.OUTPUTS
    <build-root>/dist/<lock [build].wheel>
    <build-root>/manifest/build-manifest.json (+ build-<UTC>.json)
    <build-root>/logs/build-<UTC>.log and per-step logs
    Stdout ends with WHEEL=<path>, WHEEL_SHA256=<sha>, MANIFEST=<path>.
#>
[CmdletBinding()]
param(
    [string]$LockPath = $env:NANOCA_LOCK,
    [string]$BuildRoot = $env:NANOCA_BUILD_ROOT,
    [string]$Python = $env:NANOCA_PYTHON,
    [switch]$CopyToRepoDist
)

$ErrorActionPreference = 'Continue'

$repoRoot = [System.IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))

if (-not $LockPath) { $LockPath = Join-Path $repoRoot 'upstream\nanobot.lock' }
if (-not (Test-Path -LiteralPath $LockPath -PathType Leaf)) {
    [Console]::Error.WriteLine("error: upstream lock not found: $LockPath")
    exit 1
}
$LockPath = (Resolve-Path -LiteralPath $LockPath).Path

if (-not $BuildRoot) {
    $BuildRoot = Join-Path ([System.IO.Path]::GetTempPath()) 'nanoca-build'
}
$BuildRoot = [System.IO.Path]::GetFullPath($BuildRoot)
$logDir = Join-Path $BuildRoot 'logs'
$manifestDir = Join-Path $BuildRoot 'manifest'
$distDir = Join-Path $BuildRoot 'dist'
New-Item -ItemType Directory -Force -Path $logDir, $manifestDir, $distDir | Out-Null
if (-not $env:UV_CACHE_DIR) { $env:UV_CACHE_DIR = Join-Path $BuildRoot 'uv-cache' }
New-Item -ItemType Directory -Force -Path $env:UV_CACHE_DIR | Out-Null

$stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssZ')
$builtAt = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
$logPath = Join-Path $logDir ("build-" + $stamp + ".log")
$manifestPath = Join-Path $manifestDir 'build-manifest.json'
Set-Content -LiteralPath $logPath -Value '' -Encoding UTF8

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ'), $Message
    [Console]::Error.WriteLine($Message)
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

function Stop-WithError {
    param([string]$Message)
    Write-Log ("error: " + $Message)
    exit 1
}

function Resolve-Python {
    param([string]$Explicit)
    if ($Explicit) { return $Explicit }
    if ($env:NANOCA_PYTHON) { return $env:NANOCA_PYTHON }
    foreach ($candidate in @('python', 'python3', 'py')) {
        $command = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($null -eq $command) { continue }
        & $command.Source -c 'import tomllib' 2>$null
        if ($LASTEXITCODE -eq 0) { return $command.Source }
    }
    throw 'Python >= 3.11 (with tomllib) is required; set NANOCA_PYTHON.'
}

function Invoke-Captured {
    param(
        [string]$FilePath,
        [string[]]$Arguments,
        [string]$LogFile
    )
    $lines = @(& $FilePath @Arguments 2>&1 | ForEach-Object { $_.ToString() })
    $code = $LASTEXITCODE
    if ($LogFile -and $lines.Count -gt 0) {
        Add-Content -LiteralPath $LogFile -Value ($lines -join [Environment]::NewLine) -Encoding UTF8
    }
    return [pscustomobject]@{ ExitCode = $code; Lines = $lines }
}

function Get-Sha256 {
    param([string]$FilePath)
    $stream = [System.IO.File]::OpenRead($FilePath)
    try {
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            $hash = $sha.ComputeHash($stream)
        } finally {
            $sha.Dispose()
        }
    } finally {
        $stream.Dispose()
    }
    return ([System.BitConverter]::ToString($hash) -replace '-', '').ToLowerInvariant()
}

$python = Resolve-Python -Explicit $Python
$gitExe = (Get-Command git -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $gitExe) { Stop-WithError 'git is required.' }
$copyRepo = [bool]$CopyToRepoDist
if ($env:NANOCA_COPY_WHEEL_TO_REPO -eq '1') { $copyRepo = $true }

$tmpWork = Join-Path ([System.IO.Path]::GetTempPath()) ("nanoca-build-" + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmpWork | Out-Null
$orderFile = Join-Path $tmpWork 'order.txt'
$entriesFile = Join-Path $tmpWork 'entries.txt'
$lockMetaFile = Join-Path $tmpWork 'lockmeta.txt'
$toolchainReqsFile = Join-Path $tmpWork 'toolchain-reqs.txt'

Write-Log ("build-upstream-wheel: lock=" + $LockPath)
Write-Log ("build-upstream-wheel: build_root=" + $BuildRoot)

$lockCode = @'
import sys
import tomllib

lock_path, order_path, entries_path, meta_path, reqs_path = sys.argv[1:6]
with open(lock_path, "rb") as handle:
    lock = tomllib.load(handle)
upstream = lock["upstream"]
integration = lock["integration"]
patches = lock["patches"]
build = lock["build"]
toolchain = lock.get("toolchain")
if not isinstance(toolchain, dict):
    raise SystemExit("upstream lock is missing [toolchain]")
try:
    toolchain_python = toolchain["python"]
    toolchain_uv = toolchain["uv"]
    build_table = toolchain["build"]
except KeyError as exc:
    raise SystemExit(f"upstream lock [toolchain] is missing required field {exc}") from exc
if not isinstance(toolchain_python, str) or not isinstance(toolchain_uv, str):
    raise SystemExit("upstream lock [toolchain].python and [toolchain].uv must be strings")
if not isinstance(build_table, dict):
    raise SystemExit("upstream lock [toolchain.build] must be a table")
build_reqs = {name: version for name, version in build_table.items() if isinstance(version, str)}
windows_table = build_table.get("windows")
if sys.platform.startswith("win") and isinstance(windows_table, dict):
    build_reqs.update({name: version for name, version in windows_table.items() if isinstance(version, str)})
for required_name in ("hatchling", "filelock", "loguru"):
    if required_name not in build_reqs:
        raise SystemExit(f"upstream lock [toolchain.build] is missing required build requirement {required_name}")
with open(reqs_path, "w", encoding="utf-8", newline="\n") as handle:
    for name in sorted(build_reqs):
        handle.write(f"{name}=={build_reqs[name]}\n")

with open(order_path, "w", encoding="utf-8", newline="\n") as handle:
    for name in patches["order"]:
        handle.write(str(name) + "\n")
with open(entries_path, "w", encoding="utf-8", newline="\n") as handle:
    for entry in patches["entries"]:
        handle.write(str(entry["file"]) + "|" + str(entry["sha256"]) + "\n")
with open(meta_path, "w", encoding="utf-8", newline="\n") as handle:
    handle.write("lock_schema=" + lock["schema"] + "\n")
    handle.write("repository=" + upstream["repository"] + "\n")
    handle.write("tag=" + upstream["tag"] + "\n")
    handle.write("commit=" + upstream["commit"] + "\n")
    handle.write("distribution=" + upstream["distribution"] + "\n")
    handle.write("upstream_version=" + upstream["version"] + "\n")
    handle.write("entry_point_group=" + integration["entry_point_group"] + "\n")
    handle.write("patch_series=" + integration["patch_series"] + "\n")
    handle.write("patch_directory=" + patches["directory"] + "\n")
    handle.write("local_version=" + build["local_version"] + "\n")
    handle.write("wheel_filename=" + build["wheel"] + "\n")
    handle.write("toolchain_python=" + toolchain_python + "\n")
    handle.write("toolchain_uv=" + toolchain_uv + "\n")
'@

$lockCodeFile = Join-Path $tmpWork 'lock_code.py'
[System.IO.File]::WriteAllText($lockCodeFile, $lockCode, (New-Object System.Text.UTF8Encoding($false)))
$lockResult = Invoke-Captured -FilePath $python -Arguments @($lockCodeFile, $LockPath, $orderFile, $entriesFile, $lockMetaFile, $toolchainReqsFile) -LogFile $logPath
if ($lockResult.ExitCode -ne 0) { Stop-WithError ("failed to parse upstream lock: " + $LockPath) }

$lockMeta = @{}
foreach ($line in @(Get-Content -LiteralPath $lockMetaFile)) {
    if (-not $line) { continue }
    $parts = $line.Split('=', 2)
    if ($parts.Count -eq 2) { $lockMeta[$parts[0]] = $parts[1] }
}

$lockSchema = $lockMeta['lock_schema']
$repository = $lockMeta['repository']
$tag = $lockMeta['tag']
$commit = $lockMeta['commit']
$distribution = $lockMeta['distribution']
$upstreamVersion = $lockMeta['upstream_version']
$entryPointGroup = $lockMeta['entry_point_group']
$patchSeries = $lockMeta['patch_series']
$patchDirectory = $lockMeta['patch_directory']
$localVersion = $lockMeta['local_version']
$wheelFilename = $lockMeta['wheel_filename']
$toolchainPython = $lockMeta['toolchain_python']
$toolchainUv = $lockMeta['toolchain_uv']

foreach ($required in @('repository', 'tag', 'commit', 'distribution', 'upstream_version', 'local_version', 'wheel_filename', 'patch_series', 'patch_directory', 'toolchain_python', 'toolchain_uv')) {
    if (-not $lockMeta[$required]) { Stop-WithError ("upstream lock is missing a required field (" + $required + ")") }
}
if ($commit -notmatch '^[0-9a-f]{40}$') {
    Stop-WithError ("upstream commit must be a full 40-character lowercase SHA: " + $commit)
}
if ($localVersion -eq $upstreamVersion) {
    Stop-WithError ("lock [build].local_version equals the public upstream version " + $upstreamVersion + "; a unique local version is required")
}

Write-Log ("build-upstream-wheel: upstream=" + $repository + " tag=" + $tag + " commit=" + $commit + " version=" + $upstreamVersion)
Write-Log ("build-upstream-wheel: local_version=" + $localVersion + " wheel=" + $wheelFilename)

# ---- exact build toolchain (fail closed on any mismatch) -----------------
if ($env:NANOCA_BUILD_PYTHON -and $env:NANOCA_BUILD_PYTHON -ne $toolchainPython) {
    Stop-WithError ("NANOCA_BUILD_PYTHON=" + $env:NANOCA_BUILD_PYTHON + " does not match lock [toolchain].python=" + $toolchainPython)
}
$uvExe = (Get-Command uv -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $uvExe -and $env:USERPROFILE) {
    $uvCandidate = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
    if (Test-Path -LiteralPath $uvCandidate -PathType Leaf) { $uvExe = $uvCandidate }
}
if (-not $uvExe) { Stop-WithError 'uv is required to build the wheel (https://docs.astral.sh/uv/).' }
$uvVersionString = (& $uvExe --version 2>&1 | Select-Object -First 1)
$uvVersionString = ($uvVersionString | Out-String).Trim()
if ($uvVersionString -notmatch '^uv\s+(\S+)') {
    Stop-WithError ("could not parse uv version output: " + $uvVersionString)
}
$uvVersionActual = $Matches[1]
if ($uvVersionActual -ne $toolchainUv) {
    Stop-WithError ("uv version mismatch: lock=" + $toolchainUv + " actual=" + $uvVersionActual + " (" + $uvVersionString + "); install uv " + $toolchainUv)
}

$toolchainVenv = Join-Path $BuildRoot 'toolchain-venv'
$toolchainVenvLog = Join-Path $logDir ("toolchain-venv-" + $stamp + ".log")
$toolchainInstallLog = Join-Path $logDir ("toolchain-install-" + $stamp + ".log")
$venvResult = Invoke-Captured -FilePath $uvExe -Arguments @('venv', '--python', $toolchainPython, '--clear', $toolchainVenv) -LogFile $toolchainVenvLog
if ($venvResult.ExitCode -ne 0) {
    $venvResult.Lines | Select-Object -Last 40 | ForEach-Object { [Console]::Error.WriteLine($_) }
    Stop-WithError ("failed to create locked toolchain venv (python=" + $toolchainPython + ")")
}
if (Test-Path -LiteralPath (Join-Path $toolchainVenv 'Scripts')) {
    $toolchainPythonExe = Join-Path $toolchainVenv 'Scripts\python.exe'
} else {
    $toolchainPythonExe = Join-Path $toolchainVenv 'bin/python'
}
if (-not (Test-Path -LiteralPath $toolchainPythonExe -PathType Leaf)) {
    Stop-WithError ("locked toolchain python not found at " + $toolchainPythonExe)
}
$toolchainPythonActual = (& $toolchainPythonExe -c 'import platform; print(platform.python_version())' 2>$null | Select-Object -First 1)
$toolchainPythonActual = ($toolchainPythonActual | Out-String).Trim()
if ($toolchainPythonActual -ne $toolchainPython) {
    Stop-WithError ("Python version mismatch: lock=" + $toolchainPython + " actual=" + $toolchainPythonActual)
}
$installResult = Invoke-Captured -FilePath $uvExe -Arguments @('pip', 'install', '--python', $toolchainPythonExe, '-r', $toolchainReqsFile) -LogFile $toolchainInstallLog
if ($installResult.ExitCode -ne 0) {
    $installResult.Lines | Select-Object -Last 40 | ForEach-Object { [Console]::Error.WriteLine($_) }
    Stop-WithError 'failed to install locked build toolchain'
}
$toolchainInstalledFile = Join-Path $tmpWork 'toolchain-installed.txt'
$toolchainReqsMetaFile = Join-Path $tmpWork 'toolchain-reqs-meta.txt'
$toolchainCheckOut = Join-Path $tmpWork 'toolchain-check.txt'
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$toolchainDumpCode = @'
import importlib.metadata as metadata


def normalize(name: str) -> str:
    return name.strip().lower().replace("_", "-")


rows = []
for dist in metadata.distributions():
    name = dist.metadata.get("Name")
    if name:
        rows.append((normalize(name), dist.version))
for name, version in sorted(rows):
    print(f"{name}={version}")
'@
$toolchainDumpCodeFile = Join-Path $tmpWork 'toolchain_dump.py'
[System.IO.File]::WriteAllText($toolchainDumpCodeFile, $toolchainDumpCode, $utf8NoBom)
$toolchainDumpLog = Join-Path $logDir ("toolchain-dump-" + $stamp + ".log")
$toolchainDumpResult = Invoke-Captured -FilePath $toolchainPythonExe -Arguments @($toolchainDumpCodeFile) -LogFile $toolchainDumpLog
if ($toolchainDumpResult.ExitCode -ne 0) {
    $toolchainDumpResult.Lines | ForEach-Object { [Console]::Error.WriteLine($_) }
    Stop-WithError 'failed to inspect locked build toolchain'
}
$installedLines = @($toolchainDumpResult.Lines | Where-Object { $_ -match '^[A-Za-z0-9._-]+=\S+$' })
[System.IO.File]::WriteAllText($toolchainInstalledFile, (($installedLines -join "`n") + "`n"), $utf8NoBom)
$toolchainCompareCode = @'
import sys

reqs_path, installed_path, meta_path = sys.argv[1:4]


def normalize(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def demands(path: str, separator: str) -> dict[str, str]:
    result: dict[str, str] = {}
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            name, version = line.split(separator, 1)
            result[normalize(name)] = version.strip()
    return result


expected = demands(reqs_path, "==")
actual = demands(installed_path, "=")

if actual != expected:
    missing = sorted(set(expected) - set(actual))
    unexpected = sorted(set(actual) - set(expected))
    mismatched = sorted(
        name for name in set(expected) & set(actual) if expected[name] != actual[name]
    )
    print(
        f"toolchain mismatch: missing={missing} unexpected={unexpected} mismatched={mismatched}",
        file=sys.stderr,
    )
    for name in sorted(set(expected) & set(actual)):
        print(f"  {name}: expected={expected[name]} actual={actual[name]}", file=sys.stderr)
    raise SystemExit(1)

with open(meta_path, "w", encoding="utf-8", newline="\n") as handle:
    for name in sorted(expected):
        handle.write(f"toolchain_requirement={name}|{expected[name]}|{actual[name]}\n")
'@
$toolchainCompareCodeFile = Join-Path $tmpWork 'toolchain_compare.py'
[System.IO.File]::WriteAllText($toolchainCompareCodeFile, $toolchainCompareCode, $utf8NoBom)
$toolchainCheckResult = Invoke-Captured -FilePath $python -Arguments @($toolchainCompareCodeFile, $toolchainReqsFile, $toolchainInstalledFile, $toolchainReqsMetaFile) -LogFile $toolchainCheckOut
if ($toolchainCheckResult.ExitCode -ne 0) {
    $toolchainCheckResult.Lines | ForEach-Object { [Console]::Error.WriteLine($_) }
    Stop-WithError 'build toolchain does not match upstream/nanobot.lock [toolchain]'
}
$toolchainPackageLines = @(Get-Content -LiteralPath $toolchainInstalledFile | Where-Object { $_ })
$toolchainPackages = ($toolchainPackageLines -join ', ')
Write-Log ("toolchain: python=" + $toolchainPython + " (verified) uv=" + $toolchainUv + " (verified) packages=" + $toolchainPackages)

# The series file and lock [patches].order / [[patches.entries]] must agree.
$seriesPath = Join-Path $repoRoot $patchSeries
if (-not (Test-Path -LiteralPath $seriesPath -PathType Leaf)) {
    Stop-WithError ("patch series not found: " + $seriesPath)
}
$seriesLines = @(Get-Content -LiteralPath $seriesPath | ForEach-Object {
    $line = $_.Trim()
    if (-not $line) { return }
    if ($line.StartsWith('#')) { return }
    $line
})
$orderLines = @(Get-Content -LiteralPath $orderFile | ForEach-Object { $_.Trim() } | Where-Object { $_ })
if (($seriesLines -join "`n") -ne ($orderLines -join "`n")) {
    Write-Log ("series: " + ($seriesLines -join ' '))
    Write-Log ("lock order: " + ($orderLines -join ' '))
    Stop-WithError ($patchSeries + " does not match upstream lock [patches].order")
}
Write-Log ("patch series matches lock [patches].order (" + $seriesLines.Count + " patches)")

$lockShas = @{}
$entryLines = @(Get-Content -LiteralPath $entriesFile | ForEach-Object { $_.Trim() } | Where-Object { $_ })
foreach ($line in $entryLines) {
    $parts = $line.Split('|', 2)
    if ($parts.Count -eq 2) { $lockShas[$parts[0]] = $parts[1] }
}
if ($entryLines.Count -ne $orderLines.Count) {
    Stop-WithError 'upstream lock [[patches.entries]] count does not match [patches].order'
}

$patchDir = Join-Path $repoRoot $patchDirectory
if (-not (Test-Path -LiteralPath $patchDir -PathType Container)) {
    Stop-WithError ("patch directory not found: " + $patchDir)
}

# Fresh pinned checkout outside the repository, verified by fetch-upstream.ps1.
$fetchScript = Join-Path $PSScriptRoot 'fetch-upstream.ps1'
$fetchLog = Join-Path $logDir ("fetch-" + $stamp + ".log")
$hostExe = (Get-Process -Id $PID).Path
$env:NANOCA_PYTHON = $python
Write-Log 'fetching fresh pinned checkout via scripts/fetch-upstream.ps1'
$fetchArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $fetchScript, '-LockPath', $LockPath, '-BuildRoot', $BuildRoot, '-Force')
$fetchOutput = & $hostExe @fetchArgs 2> $fetchLog
$fetchExit = $LASTEXITCODE
if ($fetchExit -ne 0) {
    if (Test-Path -LiteralPath $fetchLog) {
        Get-Content -LiteralPath $fetchLog | ForEach-Object { Write-Log $_ }
    }
    Stop-WithError ("fetch-upstream.ps1 failed (exit " + $fetchExit + "; see " + $fetchLog + ")")
}
$checkout = @($fetchOutput | Where-Object { $_ -and $_.Trim() } | Select-Object -Last 1)
if ($checkout.Count -eq 0 -or -not $checkout[0]) {
    Stop-WithError 'fetch-upstream.ps1 did not print a checkout path'
}
$checkout = $checkout[0].Trim()
if (-not (Test-Path -LiteralPath $checkout -PathType Container)) {
    Stop-WithError ("checkout path does not exist: " + $checkout)
}
$checkoutHead = (& $gitExe -C $checkout rev-parse HEAD 2>$null)
$checkoutHead = ($checkoutHead -join '').Trim()
if ($checkoutHead -ne $commit) {
    Stop-WithError ("checkout HEAD " + $checkoutHead + " does not match lock commit " + $commit)
}
Write-Log ("checkout=" + $checkout + " HEAD=" + $checkoutHead)

# Apply the patch series in order: git apply --check, then git apply. Fail fast.
$patchMeta = @()
foreach ($file in $orderLines) {
    $patchPath = Join-Path $patchDir $file
    if (-not (Test-Path -LiteralPath $patchPath -PathType Leaf)) {
        Stop-WithError ("patch not found: " + $patchPath)
    }
    if (-not $lockShas.ContainsKey($file)) {
        Stop-WithError ("no [[patches.entries]] row for " + $file)
    }
    $lockSha = $lockShas[$file]
    if ($lockSha -eq 'PENDING') {
        Stop-WithError ("upstream lock sha256 for " + $file + " is still PENDING; update upstream/nanobot.lock")
    }
    $actualSha = Get-Sha256 -FilePath $patchPath
    if ($actualSha -ne $lockSha) {
        Stop-WithError ("patch sha256 mismatch for " + $file + ": lock=" + $lockSha + " actual=" + $actualSha)
    }
    $applyLog = Join-Path $logDir ("apply-" + $stamp + "-" + $file + ".log")
    $checkResult = Invoke-Captured -FilePath $gitExe -Arguments @('-C', $checkout, 'apply', '--check', $patchPath) -LogFile $applyLog
    Write-Log ("patch " + $file + ": git apply --check exit=" + $checkResult.ExitCode)
    if ($checkResult.ExitCode -ne 0) {
        $checkResult.Lines | ForEach-Object { [Console]::Error.WriteLine($_) }
        Stop-WithError ("git apply --check failed for " + $file)
    }
    $applyResult = Invoke-Captured -FilePath $gitExe -Arguments @('-C', $checkout, 'apply', $patchPath) -LogFile $applyLog
    Write-Log ("patch " + $file + ": git apply exit=" + $applyResult.ExitCode)
    if ($applyResult.ExitCode -ne 0) {
        $applyResult.Lines | ForEach-Object { [Console]::Error.WriteLine($_) }
        Stop-WithError ("git apply failed for " + $file)
    }
    $patchMeta += ("patch=" + $file + "|" + $actualSha + "|" + $lockSha + "|" + $checkResult.ExitCode + "|" + $applyResult.ExitCode)
}

# Build metadata adaptation in the temporary checkout only.
$versionCode = @'
import re
import sys
import tomllib
from pathlib import Path

checkout = Path(sys.argv[1])
upstream_version = sys.argv[2]
local_version = sys.argv[3]
distribution = sys.argv[4]
pyproject = checkout / "pyproject.toml"
text = pyproject.read_text(encoding="utf-8")
pattern = re.compile(r'(?m)^version\s*=\s*"' + re.escape(upstream_version) + r'"\s*$')
if len(pattern.findall(text)) != 1:
    raise SystemExit(
        f"expected exactly one [project] version = \"{upstream_version}\" line in {pyproject}"
    )
updated = pattern.sub(f'version = "{local_version}"', text, count=1)
pyproject.write_text(updated, encoding="utf-8", newline="\n")
project = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project", {})
if project.get("name") != distribution:
    raise SystemExit(f"unexpected project name after patch: {project.get('name')!r}")
if project.get("version") != local_version:
    raise SystemExit(
        f"version rewrite failed: {project.get('version')!r} != {local_version!r}"
    )
print(f"pyproject name={project.get('name')} version={project.get('version')}")
'@
$versionCodeFile = Join-Path $tmpWork 'version_code.py'
[System.IO.File]::WriteAllText($versionCodeFile, $versionCode, (New-Object System.Text.UTF8Encoding($false)))
$versionResult = Invoke-Captured -FilePath $python -Arguments @($versionCodeFile, $checkout, $upstreamVersion, $localVersion, $distribution) -LogFile $logPath
if ($versionResult.ExitCode -ne 0) {
    $versionResult.Lines | ForEach-Object { [Console]::Error.WriteLine($_) }
    Stop-WithError 'failed to rewrite the temporary pyproject.toml version'
}
Write-Log ("pyproject " + (($versionResult.Lines | Where-Object { $_ }) -join ' '))

$uvVersion = $uvVersionString
$wheelOut = Join-Path $BuildRoot 'wheel-out'
if (Test-Path -LiteralPath $wheelOut) { Remove-Item -LiteralPath $wheelOut -Recurse -Force }
New-Item -ItemType Directory -Force -Path $wheelOut | Out-Null
$uvLog = Join-Path $logDir ("uv-build-" + $stamp + ".log")
$buildCommand = "NANOBOT_SKIP_WEBUI_BUILD=1 uv build --wheel --no-build-isolation --python $toolchainPython --out-dir $wheelOut $checkout"
Write-Log ("building wheel: " + $buildCommand)

$previousSkip = $env:NANOBOT_SKIP_WEBUI_BUILD
$env:NANOBOT_SKIP_WEBUI_BUILD = '1'
$uvResult = Invoke-Captured -FilePath $uvExe -Arguments @('build', '--wheel', '--no-build-isolation', '--python', $toolchainPythonExe, '--out-dir', $wheelOut, $checkout) -LogFile $uvLog
if ($null -ne $previousSkip) {
    $env:NANOBOT_SKIP_WEBUI_BUILD = $previousSkip
} else {
    Remove-Item Env:NANOBOT_SKIP_WEBUI_BUILD -ErrorAction SilentlyContinue
}
Write-Log ("uv build exit=" + $uvResult.ExitCode)
if ($uvResult.ExitCode -ne 0) {
    if (Test-Path -LiteralPath $uvLog) {
        Get-Content -LiteralPath $uvLog | Select-Object -Last 80 | ForEach-Object { [Console]::Error.WriteLine($_) }
    }
    Stop-WithError ("uv build failed (see " + $uvLog + ")")
}

$wheelPath = Join-Path $wheelOut $wheelFilename
if (-not (Test-Path -LiteralPath $wheelPath -PathType Leaf)) {
    $actual = @()
    if (Test-Path -LiteralPath $wheelOut) {
        $actual = @(Get-ChildItem -LiteralPath $wheelOut -Filter '*.whl' -ErrorAction SilentlyContinue | ForEach-Object { $_.Name })
    }
    Stop-WithError ("expected wheel '" + $wheelFilename + "' was not built; out-dir contains: " + ($actual -join ', '))
}

$metaCode = @'
import sys
import zipfile
from email.parser import Parser

with zipfile.ZipFile(sys.argv[1]) as archive:
    metadata_name = next(
        name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
    )
    message = Parser().parsestr(archive.read(metadata_name).decode("utf-8"))
name = message.get("Name")
version = message.get("Version")
if not name or not version:
    raise SystemExit("wheel METADATA is missing Name or Version")
print("name=" + str(name).strip())
print("version=" + str(version).strip())
'@
$metaCodeFile = Join-Path $tmpWork 'meta_code.py'
[System.IO.File]::WriteAllText($metaCodeFile, $metaCode, (New-Object System.Text.UTF8Encoding($false)))
$metaResult = Invoke-Captured -FilePath $python -Arguments @($metaCodeFile, $wheelPath) -LogFile $logPath
if ($metaResult.ExitCode -ne 0) {
    $metaResult.Lines | ForEach-Object { [Console]::Error.WriteLine($_) }
    Stop-WithError 'failed to read wheel METADATA'
}
$metaName = ''
$metaVersion = ''
foreach ($line in $metaResult.Lines) {
    if ($line.StartsWith('name=')) { $metaName = $line.Substring(5).Trim() }
    elseif ($line.StartsWith('version=')) { $metaVersion = $line.Substring(8).Trim() }
}
if ($metaName -ne $distribution) {
    Stop-WithError ("wheel distribution name mismatch: expected " + $distribution + ", got " + $metaName)
}
if ($metaVersion -ne $localVersion) {
    Stop-WithError ("wheel version mismatch: expected " + $localVersion + ", got " + $metaVersion)
}
if ($metaVersion -eq $upstreamVersion) {
    Stop-WithError ("wheel version equals the public upstream version " + $upstreamVersion + "; refusing public fallback")
}
if ($wheelFilename.IndexOf($localVersion, [System.StringComparison]::Ordinal) -lt 0) {
    Stop-WithError ("lock [build].wheel '" + $wheelFilename + "' does not contain local version '" + $localVersion + "'")
}
Write-Log ("verified wheel METADATA: name=" + $metaName + " version=" + $metaVersion)

$wheelDist = Join-Path $distDir $wheelFilename
Copy-Item -LiteralPath $wheelPath -Destination $wheelDist -Force
$wheelSha = Get-Sha256 -FilePath $wheelDist
Write-Log ("wheel=" + $wheelDist + " sha256=" + $wheelSha)

$copiedToRepoDist = $false
$repoDistWheel = ''
if ($copyRepo) {
    if ($env:NANOCA_REPO_DIST) {
        $repoDist = $env:NANOCA_REPO_DIST
    } else {
        $repoDist = Join-Path $repoRoot 'dist'
    }
    New-Item -ItemType Directory -Force -Path $repoDist | Out-Null
    $repoDistWheel = Join-Path $repoDist $wheelFilename
    Copy-Item -LiteralPath $wheelDist -Destination $repoDistWheel -Force
    $copiedToRepoDist = $true
    Write-Log ("copied wheel to repo dist: " + $repoDistWheel)
}
if (Test-Path -LiteralPath $wheelOut) { Remove-Item -LiteralPath $wheelOut -Recurse -Force -ErrorAction SilentlyContinue }

$metaLines = @(
    "built_at=$builtAt",
    "lock_path=$LockPath",
    "lock_schema=$lockSchema",
    "repo_root=$repoRoot",
    "repository=$repository",
    "tag=$tag",
    "commit=$commit",
    "distribution=$distribution",
    "upstream_version=$upstreamVersion",
    "local_version=$localVersion",
    "wheel_filename=$wheelFilename",
    "wheel_path=$wheelDist",
    "wheel_sha256=$wheelSha",
    "wheel_metadata_name=$metaName",
    "wheel_metadata_version=$metaVersion",
    "checkout_path=$checkout",
    "checkout_head=$checkoutHead",
    "patch_series=$patchSeries",
    "patch_directory=$patchDirectory",
    "uv_version=$uvVersion",
    "toolchain_python_locked=$toolchainPython",
    "toolchain_python_actual=$toolchainPythonActual",
    "toolchain_uv_locked=$toolchainUv",
    "toolchain_uv_actual=$uvVersionActual",
    "toolchain_uv_version_string=$uvVersionString",
    "build_command=$buildCommand",
    "build_log=$logPath",
    "fetch_log=$fetchLog",
    "uv_build_log=$uvLog",
    "manifest_path=$manifestPath",
    "copied_to_repo_dist=$($copiedToRepoDist.ToString().ToLowerInvariant())",
    "repo_dist_wheel=$repoDistWheel"
)
$metaLines += $patchMeta
$metaLines += @(Get-Content -LiteralPath $toolchainReqsMetaFile | Where-Object { $_ })
$metaFile = Join-Path $tmpWork 'meta.txt'
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($metaFile, (($metaLines -join "`n") + "`n"), $utf8NoBom)

$manifestCode = @'
import json
import sys

meta_path, manifest_path = sys.argv[1], sys.argv[2]
meta = {}
patches = []
toolchain_requirements = {}
with open(meta_path, encoding="utf-8") as handle:
    for raw in handle:
        line = raw.rstrip("\n")
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key == "patch":
            file_name, sha, lock_sha, check_rc, apply_rc = value.split("|")
            patches.append({
                "file": file_name,
                "sha256": sha,
                "lock_sha256": lock_sha,
                "sha256_matches_lock": lock_sha == sha and lock_sha != "PENDING",
                "apply_check_exit": int(check_rc),
                "apply_exit": int(apply_rc),
            })
        elif key == "toolchain_requirement":
            name, locked, actual = value.split("|")
            toolchain_requirements[name] = {"locked": locked, "actual": actual}
        else:
            meta[key] = value

manifest = {
    "schema": "nanoca.build-manifest/v1",
    "built_at": meta["built_at"],
    "lock": {"path": meta["lock_path"], "schema": meta["lock_schema"]},
    "upstream": {
        "repository": meta["repository"],
        "tag": meta["tag"],
        "commit": meta["commit"],
        "version": meta["upstream_version"],
        "distribution": meta["distribution"],
    },
    "build": {
        "local_version": meta["local_version"],
        "wheel_filename": meta["wheel_filename"],
        "uv_version": meta["uv_version"],
        "python": meta["toolchain_python_actual"],
        "env": {"NANOBOT_SKIP_WEBUI_BUILD": "1"},
        "command": meta["build_command"],
        "no_build_isolation": True,
    },
    "toolchain": {
        "lock": "upstream/nanobot.lock#toolchain",
        "python": {
            "locked": meta["toolchain_python_locked"],
            "actual": meta["toolchain_python_actual"],
        },
        "uv": {
            "locked": meta["toolchain_uv_locked"],
            "actual": meta["toolchain_uv_actual"],
            "version_string": meta["toolchain_uv_version_string"],
        },
        "requirements": toolchain_requirements,
    },
    "checkout": {"path": meta["checkout_path"], "head": meta["checkout_head"]},
    "patches": patches,
    "wheel": {
        "path": meta["wheel_path"],
        "filename": meta["wheel_filename"],
        "sha256": meta["wheel_sha256"],
        "metadata_name": meta["wheel_metadata_name"],
        "metadata_version": meta["wheel_metadata_version"],
    },
    "logs": {
        "build": meta["build_log"],
        "fetch": meta["fetch_log"],
        "uv_build": meta["uv_build_log"],
    },
    "repository": {
        "root": meta["repo_root"],
        "series": meta["patch_series"],
        "patch_directory": meta["patch_directory"],
        "copied_to_repo_dist": meta["copied_to_repo_dist"] == "true",
        "repo_dist_wheel": meta.get("repo_dist_wheel", ""),
    },
}
with open(manifest_path, "w", encoding="utf-8", newline="\n") as handle:
    json.dump(manifest, handle, indent=2, sort_keys=True)
    handle.write("\n")
'@
$manifestCodeFile = Join-Path $tmpWork 'manifest_code.py'
[System.IO.File]::WriteAllText($manifestCodeFile, $manifestCode, (New-Object System.Text.UTF8Encoding($false)))
$manifestResult = Invoke-Captured -FilePath $python -Arguments @($manifestCodeFile, $metaFile, $manifestPath) -LogFile $logPath
if ($manifestResult.ExitCode -ne 0) {
    $manifestResult.Lines | ForEach-Object { [Console]::Error.WriteLine($_) }
    Stop-WithError 'failed to write the build manifest'
}
$timestampedManifest = Join-Path $manifestDir ("build-" + $stamp + ".json")
Copy-Item -LiteralPath $manifestPath -Destination $timestampedManifest -Force
Write-Log ("manifest=" + $manifestPath + " (copy: " + $timestampedManifest + ")")
Write-Log 'build-upstream-wheel: OK'

if (Test-Path -LiteralPath $tmpWork) { Remove-Item -LiteralPath $tmpWork -Recurse -Force -ErrorAction SilentlyContinue }

Write-Output ("WHEEL=" + $wheelDist)
Write-Output ("WHEEL_SHA256=" + $wheelSha)
Write-Output ("MANIFEST=" + $manifestPath)
