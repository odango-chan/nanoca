#!/bin/sh
# Build the patched Nanobot upstream wheel from a fresh pinned checkout.
#
# Lock-driven: reads upstream/nanobot.lock for the upstream repository/tag/commit,
# the ordered patch series, the local version and the expected wheel filename.
# For each patch it runs `git apply --check` then `git apply` on a fresh checkout
# outside the repository, rewrites the temporary pyproject.toml version to the
# lock's local version, builds the wheel (NANOBOT_SKIP_WEBUI_BUILD=1), verifies
# the wheel filenames and METADATA version, copies it to <build-root>/dist, and
# writes a build manifest and raw logs under <build-root>.
set -eu

usage() {
    cat <<'EOF'
Usage: sh scripts/build-upstream-wheel.sh [--lock PATH] [--build-root DIR]
                                          [--python CMD] [--copy-to-repo-dist]

Environment:
  NANOCA_LOCK               upstream lock path (default: <repo>/upstream/nanobot.lock)
  NANOCA_BUILD_ROOT         build root outside the repository (default: ${TMPDIR:-/tmp}/nanoca-build)
  NANOCA_PYTHON             Python >= 3.11 executable used to read the lock / rewrite metadata
  NANOCA_COPY_WHEEL_TO_REPO set to 1 to also copy the wheel into <repo>/dist
  NANOCA_REPO_DIST          override the optional repo dist directory

The build Python, uv, Hatchling and the rest of the build environment are
taken from [toolchain] in upstream/nanobot.lock and are verified before the
wheel is built; NANOCA_BUILD_PYTHON, if set, must equal [toolchain].python.

Outputs:
  <build-root>/dist/<lock [build].wheel>
  <build-root>/manifest/build-manifest.json (+ build-<UTC>.json)
  <build-root>/logs/build-<UTC>.log and per-step logs

Stdout ends with: WHEEL=<path>, WHEEL_SHA256=<sha>, MANIFEST=<path>.
EOF
}

LOCK_PATH="${NANOCA_LOCK:-}"
BUILD_ROOT="${NANOCA_BUILD_ROOT:-}"
PYTHON_OVERRIDE="${NANOCA_PYTHON:-}"
COPY_TO_REPO_DIST=0
if [ "${NANOCA_COPY_WHEEL_TO_REPO:-0}" = "1" ]; then
    COPY_TO_REPO_DIST=1
fi

while [ $# -gt 0 ]; do
    case "$1" in
        --lock)
            [ $# -ge 2 ] || { echo "error: --lock requires a path" >&2; exit 2; }
            LOCK_PATH=$2
            shift 2
            ;;
        --build-root)
            [ $# -ge 2 ] || { echo "error: --build-root requires a directory" >&2; exit 2; }
            BUILD_ROOT=$2
            shift 2
            ;;
        --python)
            [ $# -ge 2 ] || { echo "error: --python requires an executable" >&2; exit 2; }
            PYTHON_OVERRIDE=$2
            shift 2
            ;;
        --copy-to-repo-dist)
            COPY_TO_REPO_DIST=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "error: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

if [ -z "$LOCK_PATH" ]; then
    LOCK_PATH="$REPO_ROOT/upstream/nanobot.lock"
fi
if [ ! -f "$LOCK_PATH" ]; then
    echo "error: upstream lock not found: $LOCK_PATH" >&2
    exit 1
fi
LOCK_DIR=$(CDPATH= cd -- "$(dirname -- "$LOCK_PATH")" && pwd)
LOCK_PATH="$LOCK_DIR/$(basename -- "$LOCK_PATH")"

resolve_python() {
    if [ -n "$PYTHON_OVERRIDE" ]; then
        printf '%s\n' "$PYTHON_OVERRIDE"
        return 0
    fi
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 &&
            "$candidate" -c 'import tomllib' >/dev/null 2>&1; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    echo "error: Python >= 3.11 (with tomllib) is required; set NANOCA_PYTHON" >&2
    return 1
}
PYTHON_BIN=$(resolve_python)

if [ -z "$BUILD_ROOT" ]; then
    BUILD_ROOT="${TMPDIR:-/tmp}/nanoca-build"
fi
mkdir -p "$BUILD_ROOT"
BUILD_ROOT=$(CDPATH= cd -- "$BUILD_ROOT" && pwd)
mkdir -p "$BUILD_ROOT/logs" "$BUILD_ROOT/manifest" "$BUILD_ROOT/dist"
if [ -z "${UV_CACHE_DIR:-}" ]; then
    UV_CACHE_DIR="$BUILD_ROOT/uv-cache"
    export UV_CACHE_DIR
fi
mkdir -p "$UV_CACHE_DIR"

STAMP=$(date -u +%Y%m%dT%H%M%SZ)
BUILT_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
LOG="$BUILD_ROOT/logs/build-$STAMP.log"
MANIFEST_PATH="$BUILD_ROOT/manifest/build-manifest.json"
: > "$LOG"

log() {
    printf '%s\n' "$*" >&2
    printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$LOG"
}

die() {
    log "error: $*"
    exit 1
}

TMP_WORK=$(mktemp -d "${TMPDIR:-/tmp}/nanoca-build.XXXXXX")
trap 'rm -rf "$TMP_WORK"' 0 HUP INT TERM

LOCK_SCHEMA=""
REPOSITORY=""
TAG=""
COMMIT=""
DISTRIBUTION=""
UPSTREAM_VERSION=""
ENTRY_POINT_GROUP=""
PATCH_SERIES=""
PATCH_DIRECTORY=""
LOCAL_VERSION=""
WHEEL_FILENAME=""

"$PYTHON_BIN" - "$LOCK_PATH" "$TMP_WORK/order.txt" "$TMP_WORK/entries.txt" "$TMP_WORK/lockmeta.txt" "$TMP_WORK/toolchain-reqs.txt" <<'PY'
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
PY

while IFS= read -r line; do
    [ -n "$line" ] || continue
    key=${line%%=*}
    value=${line#*=}
    case "$key" in
        lock_schema) LOCK_SCHEMA=$value ;;
        repository) REPOSITORY=$value ;;
        tag) TAG=$value ;;
        commit) COMMIT=$value ;;
        distribution) DISTRIBUTION=$value ;;
        upstream_version) UPSTREAM_VERSION=$value ;;
        entry_point_group) ENTRY_POINT_GROUP=$value ;;
        patch_series) PATCH_SERIES=$value ;;
        patch_directory) PATCH_DIRECTORY=$value ;;
        local_version) LOCAL_VERSION=$value ;;
        wheel_filename) WHEEL_FILENAME=$value ;;
        toolchain_python) TOOLCHAIN_PYTHON=$value ;;
        toolchain_uv) TOOLCHAIN_UV=$value ;;
    esac
done < "$TMP_WORK/lockmeta.txt"

for required in REPOSITORY TAG COMMIT DISTRIBUTION UPSTREAM_VERSION LOCAL_VERSION WHEEL_FILENAME PATCH_SERIES PATCH_DIRECTORY TOOLCHAIN_PYTHON TOOLCHAIN_UV; do
    eval "value=\${$required}"
    [ -n "$value" ] || die "upstream lock is missing a required field ($required)"
done
case "$COMMIT" in
    ''|*[!0-9a-f]*) die "upstream commit must be a full 40-character lowercase SHA: $COMMIT" ;;
esac
[ "${#COMMIT}" -eq 40 ] || die "upstream commit must be a full 40-character SHA: $COMMIT"
if [ "$LOCAL_VERSION" = "$UPSTREAM_VERSION" ]; then
    die "lock [build].local_version equals the public upstream version $UPSTREAM_VERSION; a unique local version is required"
fi

log "build-upstream-wheel: lock=$LOCK_PATH"
log "build-upstream-wheel: build_root=$BUILD_ROOT"
log "build-upstream-wheel: upstream=$REPOSITORY tag=$TAG commit=$COMMIT version=$UPSTREAM_VERSION"
log "build-upstream-wheel: local_version=$LOCAL_VERSION wheel=$WHEEL_FILENAME"

# ---- exact build toolchain (fail closed on any mismatch) -----------------
if [ -n "${NANOCA_BUILD_PYTHON:-}" ] && [ "$NANOCA_BUILD_PYTHON" != "$TOOLCHAIN_PYTHON" ]; then
    die "NANOCA_BUILD_PYTHON=$NANOCA_BUILD_PYTHON does not match lock [toolchain].python=$TOOLCHAIN_PYTHON"
fi
UV_BIN=$(command -v uv || true)
if [ -z "$UV_BIN" ] && [ -x "${HOME:-}/.local/bin/uv" ]; then
    UV_BIN="${HOME}/.local/bin/uv"
fi
[ -n "$UV_BIN" ] || die "uv is required to build the wheel (https://docs.astral.sh/uv/)"
UV_VERSION_STRING=$("$UV_BIN" --version 2>&1 | head -n 1)
UV_VERSION_ACTUAL=$(printf '%s\n' "$UV_VERSION_STRING" | awk '{print $2}')
if [ "$UV_VERSION_ACTUAL" != "$TOOLCHAIN_UV" ]; then
    die "uv version mismatch: lock=$TOOLCHAIN_UV actual=${UV_VERSION_ACTUAL:-<unknown>} ($UV_VERSION_STRING); install uv $TOOLCHAIN_UV"
fi

TOOLCHAIN_VENV="$BUILD_ROOT/toolchain-venv"
TOOLCHAIN_VENV_LOG="$BUILD_ROOT/logs/toolchain-venv-$STAMP.log"
TOOLCHAIN_INSTALL_LOG="$BUILD_ROOT/logs/toolchain-install-$STAMP.log"
if "$UV_BIN" venv --python "$TOOLCHAIN_PYTHON" --clear "$TOOLCHAIN_VENV" > "$TOOLCHAIN_VENV_LOG" 2>&1; then
    TOOLCHAIN_VENV_RC=0
else
    TOOLCHAIN_VENV_RC=$?
fi
if [ "$TOOLCHAIN_VENV_RC" -ne 0 ]; then
    tail -n 40 "$TOOLCHAIN_VENV_LOG" >&2
    die "failed to create locked toolchain venv (python=$TOOLCHAIN_PYTHON)"
fi
if [ -d "$TOOLCHAIN_VENV/Scripts" ]; then
    TOOLCHAIN_PY="$TOOLCHAIN_VENV/Scripts/python.exe"
else
    TOOLCHAIN_PY="$TOOLCHAIN_VENV/bin/python"
fi
[ -x "$TOOLCHAIN_PY" ] || die "locked toolchain python not found at $TOOLCHAIN_PY"
TOOLCHAIN_PYTHON_ACTUAL=$("$TOOLCHAIN_PY" -c 'import platform; print(platform.python_version())' 2>/dev/null)
if [ "$TOOLCHAIN_PYTHON_ACTUAL" != "$TOOLCHAIN_PYTHON" ]; then
    die "Python version mismatch: lock=$TOOLCHAIN_PYTHON actual=${TOOLCHAIN_PYTHON_ACTUAL:-<unknown>}"
fi
if "$UV_BIN" pip install --python "$TOOLCHAIN_PY" -r "$TMP_WORK/toolchain-reqs.txt" > "$TOOLCHAIN_INSTALL_LOG" 2>&1; then
    TOOLCHAIN_INSTALL_RC=0
else
    TOOLCHAIN_INSTALL_RC=$?
fi
if [ "$TOOLCHAIN_INSTALL_RC" -ne 0 ]; then
    tail -n 40 "$TOOLCHAIN_INSTALL_LOG" >&2
    die "failed to install locked build toolchain"
fi
cat > "$TMP_WORK/toolchain_dump.py" <<'PY'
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
PY
if ! "$TOOLCHAIN_PY" "$TMP_WORK/toolchain_dump.py" > "$TMP_WORK/toolchain-installed.txt" 2> "$TMP_WORK/toolchain-dump.err"; then
    cat "$TMP_WORK/toolchain-dump.err" >&2
    die "failed to inspect locked build toolchain"
fi
cat > "$TMP_WORK/toolchain_compare.py" <<'PY'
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
PY
if ! "$PYTHON_BIN" "$TMP_WORK/toolchain_compare.py" "$TMP_WORK/toolchain-reqs.txt" "$TMP_WORK/toolchain-installed.txt" "$TMP_WORK/toolchain-reqs-meta.txt" > "$TMP_WORK/toolchain-check.txt" 2>&1; then
    cat "$TMP_WORK/toolchain-check.txt" >&2
    die "build toolchain does not match upstream/nanobot.lock [toolchain]"
fi
TOOLCHAIN_PACKAGES=$(tr '\n' ' ' < "$TMP_WORK/toolchain-installed.txt" | sed 's/ $//')
log "toolchain: python=$TOOLCHAIN_PYTHON (verified) uv=$TOOLCHAIN_UV (verified) packages=$TOOLCHAIN_PACKAGES"

SERIES_PATH="$REPO_ROOT/$PATCH_SERIES"
[ -f "$SERIES_PATH" ] || die "patch series not found: $SERIES_PATH"
: > "$TMP_WORK/series.txt"
while IFS= read -r raw || [ -n "$raw" ]; do
    line=$(printf '%s' "$raw" | tr -d '\r')
    trimmed=$(printf '%s' "$line" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    [ -n "$trimmed" ] || continue
    case "$trimmed" in
        \#*) continue ;;
    esac
    printf '%s\n' "$trimmed" >> "$TMP_WORK/series.txt"
done < "$SERIES_PATH"

if ! cmp -s "$TMP_WORK/series.txt" "$TMP_WORK/order.txt"; then
    log "series: $(tr '\n' ' ' < "$TMP_WORK/series.txt")"
    log "lock order: $(tr '\n' ' ' < "$TMP_WORK/order.txt")"
    die "$PATCH_SERIES does not match upstream lock [patches].order"
fi
log "patch series matches lock [patches].order ($(wc -l < "$TMP_WORK/series.txt" | tr -d ' ') patches)"

if [ "$(wc -l < "$TMP_WORK/entries.txt" | tr -d ' ')" -ne "$(wc -l < "$TMP_WORK/order.txt" | tr -d ' ')" ]; then
    die "upstream lock [[patches.entries]] count does not match [patches].order"
fi

sha256_file() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{ print $1 }'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{ print $1 }'
    else
        "$PYTHON_BIN" -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "$1"
    fi
}

PATCH_DIR="$REPO_ROOT/$PATCH_DIRECTORY"
[ -d "$PATCH_DIR" ] || die "patch directory not found: $PATCH_DIR"

# Fresh pinned checkout outside the repository, verified by fetch-upstream.sh.
FETCH_LOG="$BUILD_ROOT/logs/fetch-$STAMP.log"
log "fetching fresh pinned checkout via scripts/fetch-upstream.sh"
if ! CHECKOUT=$(NANOCA_PYTHON="$PYTHON_BIN" sh "$SCRIPT_DIR/fetch-upstream.sh" --lock "$LOCK_PATH" --build-root "$BUILD_ROOT" --force 2>"$FETCH_LOG"); then
    cat "$FETCH_LOG" >&2
    die "fetch-upstream.sh failed (see $FETCH_LOG)"
fi
CHECKOUT=$(printf '%s\n' "$CHECKOUT" | tail -n 1)
[ -d "$CHECKOUT" ] || die "fetch-upstream.sh did not print a checkout path"
CHECKOUT_HEAD=$(git -C "$CHECKOUT" rev-parse HEAD)
[ "$CHECKOUT_HEAD" = "$COMMIT" ] || die "checkout HEAD $CHECKOUT_HEAD does not match lock commit $COMMIT"
log "checkout=$CHECKOUT HEAD=$CHECKOUT_HEAD"

# Apply the patch series in order: git apply --check, then git apply. Fail fast.
PATCHES_META="$TMP_WORK/patches.txt"
: > "$PATCHES_META"
while IFS= read -r file; do
    [ -n "$file" ] || continue
    patch_path="$PATCH_DIR/$file"
    [ -f "$patch_path" ] || die "patch not found: $patch_path"
    lock_sha=$(awk -F'|' -v f="$file" '$1 == f { print $2; exit }' "$TMP_WORK/entries.txt")
    [ -n "$lock_sha" ] || die "no [[patches.entries]] row for $file"
    actual_sha=$(sha256_file "$patch_path")
    if [ "$lock_sha" = "PENDING" ]; then
        die "upstream lock sha256 for $file is still PENDING; update upstream/nanobot.lock"
    fi
    if [ "$actual_sha" != "$lock_sha" ]; then
        die "patch sha256 mismatch for $file: lock=$lock_sha actual=$actual_sha"
    fi
    apply_log="$BUILD_ROOT/logs/apply-$STAMP-$file.log"
    if git -C "$CHECKOUT" apply --check "$patch_path" > "$apply_log" 2>&1; then
        check_rc=0
    else
        check_rc=$?
    fi
    log "patch $file: git apply --check exit=$check_rc"
    if [ "$check_rc" -ne 0 ]; then
        cat "$apply_log" >&2
        die "git apply --check failed for $file"
    fi
    if git -C "$CHECKOUT" apply "$patch_path" > "$apply_log" 2>&1; then
        apply_rc=0
    else
        apply_rc=$?
    fi
    log "patch $file: git apply exit=$apply_rc"
    if [ "$apply_rc" -ne 0 ]; then
        cat "$apply_log" >&2
        die "git apply failed for $file"
    fi
    printf 'patch=%s|%s|%s|%s|%s\n' "$file" "$actual_sha" "$lock_sha" "$check_rc" "$apply_rc" >> "$PATCHES_META"
done < "$TMP_WORK/order.txt"

# Build metadata adaptation in the temporary checkout only.
if "$PYTHON_BIN" - "$CHECKOUT" "$UPSTREAM_VERSION" "$LOCAL_VERSION" "$DISTRIBUTION" > "$TMP_WORK/version.txt" 2>&1 <<'PY'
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
PY
then
    log "$(cat "$TMP_WORK/version.txt")"
else
    cat "$TMP_WORK/version.txt" >&2
    die "failed to rewrite the temporary pyproject.toml version"
fi

UV_VERSION=$UV_VERSION_STRING
WHEEL_OUT="$BUILD_ROOT/wheel-out"
rm -rf "$WHEEL_OUT"
mkdir -p "$WHEEL_OUT"
UV_LOG="$BUILD_ROOT/logs/uv-build-$STAMP.log"
BUILD_COMMAND="NANOBOT_SKIP_WEBUI_BUILD=1 uv build --wheel --no-build-isolation --python $TOOLCHAIN_PYTHON --out-dir $WHEEL_OUT $CHECKOUT"
log "building wheel: $BUILD_COMMAND"
if NANOBOT_SKIP_WEBUI_BUILD=1 "$UV_BIN" build --wheel --no-build-isolation --python "$TOOLCHAIN_PY" --out-dir "$WHEEL_OUT" "$CHECKOUT" > "$UV_LOG" 2>&1; then
    UV_RC=0
else
    UV_RC=$?
fi
log "uv build exit=$UV_RC"
if [ "$UV_RC" -ne 0 ]; then
    tail -n 80 "$UV_LOG" >&2
    die "uv build failed (see $UV_LOG)"
fi

WHEEL_PATH="$WHEEL_OUT/$WHEEL_FILENAME"
if [ ! -f "$WHEEL_PATH" ]; then
    ACTUAL=$(ls "$WHEEL_OUT" 2>/dev/null | tr '\n' ' ' || true)
    die "expected wheel '$WHEEL_FILENAME' was not built; out-dir contains: ${ACTUAL:-<nothing>}"
fi

if "$PYTHON_BIN" - "$WHEEL_PATH" > "$TMP_WORK/wheelmeta.txt" 2>&1 <<'PY'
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
PY
then
    META_NAME=""
    META_VERSION=""
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        case "$line" in
            name=*) META_NAME=${line#name=} ;;
            version=*) META_VERSION=${line#version=} ;;
        esac
    done < "$TMP_WORK/wheelmeta.txt"
else
    cat "$TMP_WORK/wheelmeta.txt" >&2
    die "failed to read wheel METADATA"
fi

if [ "$META_NAME" != "$DISTRIBUTION" ]; then
    die "wheel distribution name mismatch: expected $DISTRIBUTION, got $META_NAME"
fi
if [ "$META_VERSION" != "$LOCAL_VERSION" ]; then
    die "wheel version mismatch: expected $LOCAL_VERSION, got $META_VERSION"
fi
if [ "$META_VERSION" = "$UPSTREAM_VERSION" ]; then
    die "wheel version equals the public upstream version $UPSTREAM_VERSION; refusing public fallback"
fi
case "$WHEEL_FILENAME" in
    *"$LOCAL_VERSION"*) ;;
    *) die "lock [build].wheel '$WHEEL_FILENAME' does not contain local version '$LOCAL_VERSION'" ;;
esac
log "verified wheel METADATA: name=$META_NAME version=$META_VERSION"

DIST_DIR="$BUILD_ROOT/dist"
mkdir -p "$DIST_DIR"
cp -f "$WHEEL_PATH" "$DIST_DIR/$WHEEL_FILENAME"
WHEEL_DIST="$DIST_DIR/$WHEEL_FILENAME"
WHEEL_SHA=$(sha256_file "$WHEEL_DIST")
log "wheel=$WHEEL_DIST sha256=$WHEEL_SHA"

COPIED_TO_REPO_DIST="false"
REPO_DIST_WHEEL=""
if [ "$COPY_TO_REPO_DIST" -eq 1 ]; then
    REPO_DIST="${NANOCA_REPO_DIST:-$REPO_ROOT/dist}"
    mkdir -p "$REPO_DIST"
    cp -f "$WHEEL_DIST" "$REPO_DIST/$WHEEL_FILENAME"
    COPIED_TO_REPO_DIST="true"
    REPO_DIST_WHEEL="$REPO_DIST/$WHEEL_FILENAME"
    log "copied wheel to repo dist: $REPO_DIST_WHEEL"
fi
rm -rf "$WHEEL_OUT"

META="$TMP_WORK/meta.txt"
: > "$META"
{
    printf 'built_at=%s\n' "$BUILT_AT"
    printf 'lock_path=%s\n' "$LOCK_PATH"
    printf 'lock_schema=%s\n' "$LOCK_SCHEMA"
    printf 'repo_root=%s\n' "$REPO_ROOT"
    printf 'repository=%s\n' "$REPOSITORY"
    printf 'tag=%s\n' "$TAG"
    printf 'commit=%s\n' "$COMMIT"
    printf 'distribution=%s\n' "$DISTRIBUTION"
    printf 'upstream_version=%s\n' "$UPSTREAM_VERSION"
    printf 'local_version=%s\n' "$LOCAL_VERSION"
    printf 'wheel_filename=%s\n' "$WHEEL_FILENAME"
    printf 'wheel_path=%s\n' "$WHEEL_DIST"
    printf 'wheel_sha256=%s\n' "$WHEEL_SHA"
    printf 'wheel_metadata_name=%s\n' "$META_NAME"
    printf 'wheel_metadata_version=%s\n' "$META_VERSION"
    printf 'checkout_path=%s\n' "$CHECKOUT"
    printf 'checkout_head=%s\n' "$CHECKOUT_HEAD"
    printf 'patch_series=%s\n' "$PATCH_SERIES"
    printf 'patch_directory=%s\n' "$PATCH_DIRECTORY"
    printf 'uv_version=%s\n' "$UV_VERSION"
    printf 'toolchain_python_locked=%s\n' "$TOOLCHAIN_PYTHON"
    printf 'toolchain_python_actual=%s\n' "$TOOLCHAIN_PYTHON_ACTUAL"
    printf 'toolchain_uv_locked=%s\n' "$TOOLCHAIN_UV"
    printf 'toolchain_uv_actual=%s\n' "$UV_VERSION_ACTUAL"
    printf 'toolchain_uv_version_string=%s\n' "$UV_VERSION_STRING"
    printf 'build_command=%s\n' "$BUILD_COMMAND"
    printf 'build_log=%s\n' "$LOG"
    printf 'fetch_log=%s\n' "$FETCH_LOG"
    printf 'uv_build_log=%s\n' "$UV_LOG"
    printf 'manifest_path=%s\n' "$MANIFEST_PATH"
    printf 'copied_to_repo_dist=%s\n' "$COPIED_TO_REPO_DIST"
    printf 'repo_dist_wheel=%s\n' "$REPO_DIST_WHEEL"
} >> "$META"
cat "$PATCHES_META" >> "$META"
cat "$TMP_WORK/toolchain-reqs-meta.txt" >> "$META"

"$PYTHON_BIN" - "$META" "$MANIFEST_PATH" <<'PY'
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
with open(manifest_path, "w", encoding="utf-8") as handle:
    json.dump(manifest, handle, indent=2, sort_keys=True)
    handle.write("\n")
PY
cp -f "$MANIFEST_PATH" "$BUILD_ROOT/manifest/build-$STAMP.json"
log "manifest=$MANIFEST_PATH (copy: $BUILD_ROOT/manifest/build-$STAMP.json)"
log "build-upstream-wheel: OK"

printf 'WHEEL=%s\n' "$WHEEL_DIST"
printf 'WHEEL_SHA256=%s\n' "$WHEEL_SHA"
printf 'MANIFEST=%s\n' "$MANIFEST_PATH"
