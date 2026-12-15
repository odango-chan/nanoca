#requires -Version 5.1
<#
.SYNOPSIS
    Fetch the pinned Nanobot upstream commit into a temporary checkout outside the repository.

.DESCRIPTION
    Reads upstream/nanobot.lock (or -LockPath / NANOCA_LOCK) and materializes the exact
    pinned commit at:
        <build-root>/upstream-src/nanobot-<tag>
    The default build root is %TEMP%\nanoca-build (override with -BuildRoot or
    NANOCA_BUILD_ROOT). The checkout is verified with `git rev-parse HEAD` and, when the
    remote tag is available, `git ls-remote --tags` for the pinned tag.

    Only the checkout path is written to stdout. Diagnostics go to stderr.

.PARAMETER LockPath
    Path to upstream/nanobot.lock. Defaults to NANOCA_LOCK or <repo>/upstream/nanobot.lock.

.PARAMETER BuildRoot
    Build root outside the repository. Defaults to NANOCA_BUILD_ROOT or %TEMP%\nanoca-build.

.PARAMETER Force
    Delete any existing checkout and fetch a fresh one even if it is already clean at the pin.
#>
[CmdletBinding()]
param(
    [string]$LockPath = $env:NANOCA_LOCK,
    [string]$BuildRoot = $env:NANOCA_BUILD_ROOT,
    [switch]$Force
)

$ErrorActionPreference = 'Continue'

function Write-Diag {
    param([string]$Message)
    [Console]::Error.WriteLine($Message)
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
    throw 'Python >= 3.11 (with tomllib) is required to read upstream/nanobot.lock; set NANOCA_PYTHON.'
}

function Invoke-Git {
    param([string[]]$Arguments)
    $executable = $Arguments[0]
    $rest = @($Arguments | Select-Object -Skip 1)
    & $executable @rest 2>&1 | ForEach-Object { [Console]::Error.WriteLine($_.ToString()) }
    return $LASTEXITCODE
}

$scriptDir = Split-Path -Parent $PSScriptRoot
if (-not $LockPath) { $LockPath = Join-Path $scriptDir 'upstream\nanobot.lock' }
if (-not (Test-Path -LiteralPath $LockPath -PathType Leaf)) {
    throw "upstream lock not found: $LockPath"
}
$LockPath = (Resolve-Path -LiteralPath $LockPath).Path

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw 'git is required.'
}

if (-not $BuildRoot) {
    $BuildRoot = Join-Path ([System.IO.Path]::GetTempPath()) 'nanoca-build'
}
$BuildRoot = [System.IO.Path]::GetFullPath($BuildRoot)

$python = Resolve-Python -Explicit $env:NANOCA_PYTHON

$tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("nanoca-fetch-" + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tmpDir | Out-Null
$lockCodeFile = Join-Path $tmpDir 'read_lock.py'
$lockCode = @'
import sys
import tomllib

with open(sys.argv[1], "rb") as handle:
    lock = tomllib.load(handle)
upstream = lock["upstream"]
print("repository=" + upstream["repository"])
print("tag=" + upstream["tag"])
print("commit=" + upstream["commit"])
print("version=" + upstream["version"])
'@
[System.IO.File]::WriteAllText($lockCodeFile, $lockCode, (New-Object System.Text.UTF8Encoding($false)))

$lockLines = & $python $lockCodeFile $LockPath
if ($LASTEXITCODE -ne 0) { throw "failed to parse upstream lock: $LockPath" }
$lock = @{}
foreach ($line in $lockLines) {
    if (-not $line) { continue }
    $key, $value = $line.Split('=', 2)
    $lock[$key] = $value
}
Remove-Item -LiteralPath $tmpDir -Recurse -Force -ErrorAction SilentlyContinue

$repository = if ($env:NANOCA_UPSTREAM_REPO) { $env:NANOCA_UPSTREAM_REPO } else { $lock['repository'] }
$tag = if ($env:NANOCA_UPSTREAM_TAG) { $env:NANOCA_UPSTREAM_TAG } else { $lock['tag'] }
$commit = if ($env:NANOCA_UPSTREAM_COMMIT) { $env:NANOCA_UPSTREAM_COMMIT } else { $lock['commit'] }
if ($commit -notmatch '^[0-9a-f]{40}$') {
    throw "upstream lock commit must be a full 40-character SHA: $commit"
}
if (-not $repository) { throw 'upstream repository is empty' }
if (-not $tag) { throw 'upstream tag is empty' }

$upstreamRoot = Join-Path $BuildRoot 'upstream-src'
$checkout = Join-Path $upstreamRoot ("nanobot-" + $tag)
$checkout = [System.IO.Path]::GetFullPath($checkout)

Write-Diag "fetch-upstream: repository=$repository tag=$tag commit=$commit"
Write-Diag "fetch-upstream: checkout=$checkout"

$reuse = $false
if (-not $Force -and (Test-Path -LiteralPath (Join-Path $checkout '.git'))) {
    $head = (& git -C $checkout rev-parse HEAD 2>$null)
    $headExit = $LASTEXITCODE
    $dirty = (& git -C $checkout status --porcelain 2>$null)
    if ($headExit -eq 0 -and ($head -join '').Trim() -eq $commit -and -not ($dirty -join '').Trim()) {
        $reuse = $true
        Write-Diag 'fetch-upstream: reusing clean checkout at the pinned commit (use -Force to refresh)'
    }
}

if (-not $reuse) {
    if (Test-Path -LiteralPath $checkout) {
        $expectedPrefix = [System.IO.Path]::GetFullPath($upstreamRoot) + [System.IO.Path]::DirectorySeparatorChar
        if (-not $checkout.StartsWith($expectedPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "refusing to remove unexpected checkout path: $checkout"
        }
        Remove-Item -LiteralPath $checkout -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $checkout | Out-Null
    $rc = Invoke-Git @('git', '-C', $checkout, 'init', '--quiet')
    if ($rc -ne 0) { throw "git init failed (exit $rc)" }
    foreach ($configArgs in @(
        @('git', '-C', $checkout, 'config', 'core.autocrlf', 'false'),
        @('git', '-C', $checkout, 'config', 'core.eol', 'lf'),
        @('git', '-C', $checkout, 'remote', 'add', 'origin', $repository)
    )) {
        $rc = Invoke-Git $configArgs
        if ($rc -ne 0) { throw "git configuration failed (exit $rc): $($configArgs -join ' ')" }
    }

    $rc = Invoke-Git @('git', '-C', $checkout, 'fetch', '--depth', '1', 'origin', $commit)
    if ($rc -ne 0) {
        Write-Diag "fetch-upstream: direct commit fetch failed (exit $rc); retrying via tag $tag"
        $rc = Invoke-Git @('git', '-C', $checkout, 'fetch', '--depth', '1', 'origin', "refs/tags/$tag")
        if ($rc -ne 0) { throw "git fetch failed for commit $commit and tag $tag (exit $rc)" }
    }
    $rc = Invoke-Git @('git', '-C', $checkout, 'checkout', '--quiet', '--detach', 'FETCH_HEAD')
    if ($rc -ne 0) { throw "git checkout of $commit failed (exit $rc)" }
}

$head = (& git -C $checkout rev-parse HEAD 2>$null)
if ($LASTEXITCODE -ne 0) { throw "unable to read HEAD of $checkout" }
$head = ($head -join '').Trim()
if ($head -ne $commit) {
    throw "checkout HEAD mismatch: expected $commit, got $head"
}

$dirty = (& git -C $checkout status --porcelain 2>$null)
if (($dirty -join '').Trim()) {
    throw "checkout is not clean: $checkout"
}

$tagLines = @(& git ls-remote --tags $repository "refs/tags/$tag" "refs/tags/$tag^{}" 2>$null)
if ($LASTEXITCODE -ne 0) {
    Write-Diag "fetch-upstream: warning: could not query remote tag $tag; commit was verified by HEAD only"
} elseif (-not $tagLines -or -not (($tagLines | Where-Object { $_ }).Count)) {
    Write-Diag "fetch-upstream: warning: tag $tag is not available from the remote; commit was verified by HEAD only"
} else {
    $peeled = $null
    $direct = $null
    foreach ($line in $tagLines) {
        if (-not $line) { continue }
        $parts = $line -split '\s+'
        if ($parts.Count -lt 2) { continue }
        if ($parts[1] -eq "refs/tags/$tag^{}") { $peeled = $parts[0] }
        elseif ($parts[1] -eq "refs/tags/$tag") { $direct = $parts[0] }
    }
    $tagCommit = if ($peeled) { $peeled } else { $direct }
    if (-not $tagCommit) {
        Write-Diag "fetch-upstream: warning: tag $tag not found in ls-remote output; commit was verified by HEAD only"
    } elseif ($tagCommit -ne $commit) {
        throw "tag $tag resolves to $tagCommit, but the lock pins $commit"
    } else {
        Write-Diag "fetch-upstream: verified tag $tag resolves to $commit"
    }
}

Write-Diag 'fetch-upstream: OK'
Write-Output $checkout
