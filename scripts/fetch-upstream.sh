#!/bin/sh
# Fetch the pinned Nanobot upstream commit into a temporary checkout outside the repository.
#
# Reads upstream/nanobot.lock (or --lock / NANOCA_LOCK), materializes the exact pinned
# commit at <build-root>/upstream-src/nanobot-<tag>, and verifies HEAD together with the
# remote tag when available. Only the checkout path is printed on stdout; diagnostics go
# to stderr.
set -eu

usage() {
    cat <<'EOF'
Usage: sh scripts/fetch-upstream.sh [--lock PATH] [--build-root DIR] [--force]

Reads upstream/nanobot.lock (or --lock / NANOCA_LOCK), fetches the exact pinned
commit into <build-root>/upstream-src/nanobot-<tag>, verifies HEAD (and the tag
when available), and prints only the checkout path on stdout.

Environment:
  NANOCA_LOCK              path to upstream/nanobot.lock
  NANOCA_BUILD_ROOT        build root outside the repository (default: ${TMPDIR:-/tmp}/nanoca-build)
  NANOCA_PYTHON            Python >= 3.11 executable used to read the lock
  NANOCA_UPSTREAM_REPO     override [upstream].repository
  NANOCA_UPSTREAM_COMMIT   override [upstream].commit (full 40-hex SHA)
  NANOCA_UPSTREAM_TAG      override [upstream].tag

Options:
  --lock PATH        upstream lock file (default: <repo>/upstream/nanobot.lock)
  --build-root DIR   build root outside the repository
  --force            delete an existing checkout and fetch a fresh one
EOF
}

LOCK_PATH="${NANOCA_LOCK:-}"
BUILD_ROOT="${NANOCA_BUILD_ROOT:-}"
FORCE=0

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
        --force)
            FORCE=1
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

if ! command -v git >/dev/null 2>&1; then
    echo "error: git is required" >&2
    exit 1
fi

resolve_python() {
    if [ -n "${NANOCA_PYTHON:-}" ]; then
        printf '%s\n' "$NANOCA_PYTHON"
        return 0
    fi
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 &&
            "$candidate" -c 'import tomllib' >/dev/null 2>&1; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    echo "error: Python >= 3.11 (with tomllib) is required to read the lock; set NANOCA_PYTHON" >&2
    return 1
}
PYTHON_BIN=$(resolve_python)

if [ -z "$BUILD_ROOT" ]; then
    BUILD_ROOT="${TMPDIR:-/tmp}/nanoca-build"
fi
mkdir -p "$BUILD_ROOT"
BUILD_ROOT=$(CDPATH= cd -- "$BUILD_ROOT" && pwd)

LOCK_VALUES=$(mktemp "${TMPDIR:-/tmp}/nanoca-lock.XXXXXX")
trap 'rm -f "$LOCK_VALUES"' 0 HUP INT TERM

"$PYTHON_BIN" - "$LOCK_PATH" > "$LOCK_VALUES" <<'PY'
import sys

import tomllib

with open(sys.argv[1], "rb") as handle:
    lock = tomllib.load(handle)
upstream = lock["upstream"]
print("repository=" + upstream["repository"])
print("tag=" + upstream["tag"])
print("commit=" + upstream["commit"])
print("version=" + upstream["version"])
PY

REPOSITORY=""
TAG=""
COMMIT=""
while IFS= read -r line; do
    [ -n "$line" ] || continue
    key=${line%%=*}
    value=${line#*=}
    case "$key" in
        repository) REPOSITORY=$value ;;
        tag) TAG=$value ;;
        commit) COMMIT=$value ;;
    esac
done < "$LOCK_VALUES"

if [ -n "${NANOCA_UPSTREAM_REPO:-}" ]; then REPOSITORY=$NANOCA_UPSTREAM_REPO; fi
if [ -n "${NANOCA_UPSTREAM_TAG:-}" ]; then TAG=$NANOCA_UPSTREAM_TAG; fi
if [ -n "${NANOCA_UPSTREAM_COMMIT:-}" ]; then COMMIT=$NANOCA_UPSTREAM_COMMIT; fi

case "$COMMIT" in
    ''|*[!0-9a-f]*)
        echo "error: upstream commit must be a full 40-character lowercase SHA: $COMMIT" >&2
        exit 1
        ;;
esac
if [ "${#COMMIT}" -ne 40 ]; then
    echo "error: upstream commit must be a full 40-character SHA: $COMMIT" >&2
    exit 1
fi
if [ -z "$REPOSITORY" ]; then echo "error: upstream repository is empty" >&2; exit 1; fi
if [ -z "$TAG" ]; then echo "error: upstream tag is empty" >&2; exit 1; fi

UPSTREAM_ROOT="$BUILD_ROOT/upstream-src"
CHECKOUT="$UPSTREAM_ROOT/nanobot-$TAG"

log() {
    printf '%s\n' "$*" >&2
}

log "fetch-upstream: repository=$REPOSITORY tag=$TAG commit=$COMMIT"
log "fetch-upstream: checkout=$CHECKOUT"

REUSE=0
if [ "$FORCE" -eq 0 ] && [ -d "$CHECKOUT/.git" ]; then
    head=$(git -C "$CHECKOUT" rev-parse HEAD 2>/dev/null || true)
    dirty=$(git -C "$CHECKOUT" status --porcelain 2>/dev/null || true)
    if [ "$head" = "$COMMIT" ] && [ -z "$dirty" ]; then
        REUSE=1
        log "fetch-upstream: reusing clean checkout at the pinned commit (use --force to refresh)"
    fi
fi

if [ "$REUSE" -eq 0 ]; then
    if [ -e "$CHECKOUT" ]; then
        case "$CHECKOUT" in
            "$UPSTREAM_ROOT"/*)
                rm -rf -- "$CHECKOUT"
                ;;
            *)
                echo "error: refusing to remove unexpected checkout path: $CHECKOUT" >&2
                exit 1
                ;;
        esac
    fi
    mkdir -p "$CHECKOUT"
    git -C "$CHECKOUT" init --quiet
    git -C "$CHECKOUT" config core.autocrlf false
    git -C "$CHECKOUT" config core.eol lf
    git -C "$CHECKOUT" remote add origin "$REPOSITORY"
    if ! git -C "$CHECKOUT" fetch --depth 1 origin "$COMMIT" >&2; then
        log "fetch-upstream: direct commit fetch failed; retrying via tag $TAG"
        git -C "$CHECKOUT" fetch --depth 1 origin "refs/tags/$TAG" >&2
    fi
    git -C "$CHECKOUT" checkout --quiet --detach FETCH_HEAD >&2
fi

HEAD_SHA=$(git -C "$CHECKOUT" rev-parse HEAD)
if [ "$HEAD_SHA" != "$COMMIT" ]; then
    echo "error: checkout HEAD mismatch: expected $COMMIT, got $HEAD_SHA" >&2
    exit 1
fi
if [ -n "$(git -C "$CHECKOUT" status --porcelain)" ]; then
    echo "error: checkout is not clean: $CHECKOUT" >&2
    exit 1
fi

TAG_LINES=$(git ls-remote --tags "$REPOSITORY" "refs/tags/$TAG" "refs/tags/$TAG^{}" 2>/dev/null || true)
if [ -z "$TAG_LINES" ]; then
    log "fetch-upstream: warning: tag $TAG is not available from the remote; commit was verified by HEAD only"
else
    TAG_COMMIT=$(printf '%s\n' "$TAG_LINES" | awk -v tag="$TAG" '$2 == "refs/tags/" tag "^{}" { print $1 }' | head -n 1)
    if [ -z "$TAG_COMMIT" ]; then
        TAG_COMMIT=$(printf '%s\n' "$TAG_LINES" | awk -v tag="$TAG" '$2 == "refs/tags/" tag { print $1 }' | head -n 1)
    fi
    if [ -z "$TAG_COMMIT" ]; then
        log "fetch-upstream: warning: tag $TAG not found in ls-remote output; commit was verified by HEAD only"
    elif [ "$TAG_COMMIT" != "$COMMIT" ]; then
        echo "error: tag $TAG resolves to $TAG_COMMIT, but the lock pins $COMMIT" >&2
        exit 1
    else
        log "fetch-upstream: verified tag $TAG resolves to $COMMIT"
    fi
fi

log "fetch-upstream: OK"
printf '%s\n' "$CHECKOUT"
