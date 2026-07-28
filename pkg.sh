#!/usr/bin/env bash
# Create a lean source archive of hermes-agent.
#
# By default uses `git archive`, which only includes tracked files and
# automatically skips local artifacts (.gitignore'd): node_modules,
# __pycache__, .venv, build outputs, .env, .git/cursor, etc.
#
# Usage:
#   ./pkg.sh                          # hermes-agent.zip in repo root
#   ./pkg.sh -o /tmp/hermes.zip       # custom output path
#   ./pkg.sh --list                   # preview files (no archive written)
#   ./pkg.sh -f tar.gz                # tar.gz instead of zip
#   ./pkg.sh --ref v0.14.0            # archive a specific tag/commit
#   ./pkg.sh --worktree               # tar worktree with exclude rules (uncommitted ok)
#
# The --worktree mode is for dirty trees or non-git copies; prefer the
# default git-archive path for reproducible packages.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$SCRIPT_DIR"
PROJECT_NAME="hermes-agent"

OUTPUT=""
FORMAT="zip"
GIT_REF="HEAD"
MODE="archive"  # archive | worktree
LIST_ONLY=false
LEAN=true

usage() {
    cat <<'EOF'
Usage: pkg.sh [options]

Options:
  -o, --output PATH   Output archive path (default: ./hermes-agent.zip)
  -f, --format FMT    Archive format: zip (default) or tar.gz
      --zip           Same as -f zip
      --tar.gz        Same as -f tar.gz
  -r, --ref REF       Git ref to archive (default: HEAD)
      --worktree      Package working tree via tar+excludes (includes uncommitted changes)
      --full          Include tracked build artifacts (ui-tui/dist, web_dist, etc.)
      --list          List files that would be packaged, then exit
  -h, --help          Show this help

By default, lean mode skips local artifacts (node_modules, caches, .env, …)
and tracked build outputs that can be regenerated (ui-tui/dist, web_dist).

Examples:
  ./pkg.sh
  ./pkg.sh -o ~/Downloads/hermes-agent.zip
  ./pkg.sh --list
  ./pkg.sh -f tar.gz -o ../hermes-agent.tar.gz
  ./pkg.sh --worktree          # dirty tree / uncommitted changes
EOF
}

log()  { printf '→ %s\n' "$*" >&2; }
die()  { printf 'error: %s\n' "$*" >&2; exit 1; }

human_size() {
    local bytes="$1"
    if command -v numfmt >/dev/null 2>&1; then
        numfmt --to=iec-i --suffix=B "$bytes"
    elif [ "$bytes" -ge 1073741824 ]; then
        printf '%.1fGB' "$(awk "BEGIN {print $bytes/1073741824}")"
    elif [ "$bytes" -ge 1048576 ]; then
        printf '%.1fMB' "$(awk "BEGIN {print $bytes/1048576}")"
    elif [ "$bytes" -ge 1024 ]; then
        printf '%.1fKB' "$(awk "BEGIN {print $bytes/1024}")"
    else
        printf '%dB' "$bytes"
    fi
}

default_output_path() {
    case "$FORMAT" in
        tar.gz) printf '%s/%s.tar.gz' "$REPO_ROOT" "$PROJECT_NAME" ;;
        zip)    printf '%s/%s.zip' "$REPO_ROOT" "$PROJECT_NAME" ;;
        *) die "unsupported format: $FORMAT" ;;
    esac
}

ARCHIVE_PATHSPECS=()

archive_pathspecs() {
    ARCHIVE_PATHSPECS=(.)
    if [ "$LEAN" = true ]; then
        ARCHIVE_PATHSPECS+=(
            ':(exclude)ui-tui/dist'
            ':(exclude)hermes_cli/web_dist'
            ':(exclude)hermes_cli/tui_dist'
            ':(exclude)website/static/api/skills-index.json'
            ':(exclude)website/static/api/skills.json'
            ':(exclude)website/static/api/skills-meta.json'
            ':(exclude)website/static/api/automation-blueprints-index.json'
        )
    fi
}

# Directory/file names pruned recursively in --worktree mode.
worktree_find_prune_args() {
    local base="$1"
    printf '%s\n' \
        -name node_modules \
        -o -name __pycache__ \
        -o -name .git \
        -o -name .DS_Store \
        -o -name .pytest_cache \
        -o -name .mypy_cache \
        -o -name .ruff_cache \
        -o -name .venv \
        -o -name venv \
        -o -name .venv.old \
        -o -name venv.old \
        -o -name .env \
        -o -name '.env.*' \
        -o -name .hermes \
        -o -name .hermes-docker \
        -o -name .cursor \
        -o -name .codex \
        -o -name .gemini \
        -o -name .zed \
        -o -name .direnv \
        -o -name .pip-cache \
        -o -name .uv-cache \
        -o -name .worktrees \
        -o -name hermes_agent.egg-info \
        -o -name .pytest-cache \
        -o -name browser-use \
        -o -name agent-browser \
        -o -name wandb \
        -o -name testlogs \
        -o -name result \
        -o -name .update-incomplete \
        -o -name .update-incomplete.lock \
        -o -name '*.pyc' \
        -o -name '*.pyo' \
        -o -name '*.pem' \
        -o -name '*.ppk'
    if [ "$LEAN" = true ]; then
        printf '%s\n' \
            -o -path "$base/hermes_cli/web_dist" \
            -o -path "$base/hermes_cli/web_dist/*" \
            -o -path "$base/hermes_cli/tui_dist" \
            -o -path "$base/hermes_cli/tui_dist/*" \
            -o -path "$base/ui-tui/dist" \
            -o -path "$base/ui-tui/dist/*" \
            -o -path "$base/ui-tui/node_modules" \
            -o -path "$base/ui-tui/node_modules/*" \
            -o -path "$base/apps/desktop/build" \
            -o -path "$base/apps/desktop/build/*" \
            -o -path "$base/apps/desktop/dist" \
            -o -path "$base/apps/desktop/dist/*" \
            -o -path "$base/apps/desktop/release" \
            -o -path "$base/apps/desktop/release/*" \
            -o -path "$base/website/static/api/skills-index.json" \
            -o -path "$base/website/static/api/skills.json" \
            -o -path "$base/website/static/api/skills-meta.json" \
            -o -path "$base/website/static/api/automation-blueprints-index.json" \
            -o -path "$base/scripts/out" \
            -o -path "$base/scripts/out/*"
    fi
}

worktree_root_name() {
    basename "$REPO_ROOT"
}

worktree_find_files() {
    local root_name parent base
    root_name="$(worktree_root_name)"
    parent="$(dirname "$REPO_ROOT")"
    base="$parent/$root_name"

    local -a prune_args=()
    while IFS= read -r arg; do
        [ -n "$arg" ] || continue
        prune_args+=("$arg")
    done < <(worktree_find_prune_args "$base")

    find "$base" \( "${prune_args[@]}" \) -prune -o -type f -print \
        | sed "s|^$parent/||" \
        | LC_ALL=C sort
}

list_archive_files() {
    if [ "$MODE" = "archive" ]; then
        archive_pathspecs
        git -C "$REPO_ROOT" archive --format=tar "$GIT_REF" -- "${ARCHIVE_PATHSPECS[@]}" \
            | tar -tf - \
            | LC_ALL=C sort -u
    else
        worktree_find_files
    fi
}

write_archive() {
    local dest="$1"
    local dest_dir
    dest_dir="$(dirname "$dest")"
    mkdir -p "$dest_dir"

    if [ "$MODE" = "archive" ]; then
        archive_pathspecs
        case "$FORMAT" in
            tar.gz)
                git -C "$REPO_ROOT" archive --format=tar.gz \
                    --prefix="${PROJECT_NAME}/" \
                    "$GIT_REF" \
                    "${ARCHIVE_PATHSPECS[@]}" \
                    -o "$dest"
                ;;
            zip)
                git -C "$REPO_ROOT" archive --format=zip \
                    --prefix="${PROJECT_NAME}/" \
                    "$GIT_REF" \
                    "${ARCHIVE_PATHSPECS[@]}" \
                    -o "$dest"
                ;;
            *)
                die "unsupported format: $FORMAT"
                ;;
        esac
        return
    fi

    local parent
    parent="$(dirname "$REPO_ROOT")"

    case "$FORMAT" in
        tar.gz)
            COPYFILE_DISABLE=1 worktree_find_files \
                | tar -czf "$dest" -C "$parent" -T -
            ;;
        zip)
            if ! command -v zip >/dev/null 2>&1; then
                die "zip command not found; use --format tar.gz or install zip"
            fi
            local tmp_tgz
            tmp_tgz="$(mktemp "${TMPDIR:-/tmp}/hermes-pkg.XXXXXX.tar.gz")"
            COPYFILE_DISABLE=1 worktree_find_files \
                | tar -czf "$tmp_tgz" -C "$parent" -T -
            (cd "$(dirname "$tmp_tgz")" && zip -q -j "$dest" "$(basename "$tmp_tgz")")
            rm -f "$tmp_tgz"
            ;;
        *)
            die "unsupported format: $FORMAT"
            ;;
    esac
}

while [ $# -gt 0 ]; do
    case "$1" in
        -o|--output)  OUTPUT="${2:-}"; shift 2 ;;
        -f|--format)  FORMAT="${2:-}"; shift 2 ;;
        --zip)        FORMAT="zip"; shift ;;
        --tar.gz)     FORMAT="tar.gz"; shift ;;
        -r|--ref)     GIT_REF="${2:-}"; MODE="archive"; shift 2 ;;
        --worktree)   MODE="worktree"; shift ;;
        --full)       LEAN=false; shift ;;
        --list)       LIST_ONLY=true; shift ;;
        -h|--help)    usage; exit 0 ;;
        *) die "unknown option: $1 (try --help)" ;;
    esac
done

case "$FORMAT" in
    tar.gz|zip) ;;
    tgz) FORMAT="tar.gz" ;;
    *) die "unsupported format: $FORMAT (use tar.gz or zip)" ;;
esac

if [ "$MODE" = "archive" ]; then
    git -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1 \
        || die "not a git repository; use --worktree to package without git"
    git -C "$REPO_ROOT" rev-parse --verify "$GIT_REF^{commit}" >/dev/null 2>&1 \
        || die "git ref not found: $GIT_REF"
fi

if [ -z "$OUTPUT" ]; then
    OUTPUT="$(default_output_path)"
fi

if [ "$LIST_ONLY" = true ]; then
    log "files that would be packaged ($MODE mode):"
    list_archive_files
    exit 0
fi

if [ -e "$OUTPUT" ]; then
    log "overwriting existing file: $OUTPUT"
    rm -f "$OUTPUT"
fi

log "packaging $PROJECT_NAME ($MODE mode, lean=$LEAN)"
[ "$MODE" = "archive" ] && log "git ref: $GIT_REF"
log "format:  $FORMAT"
log "output:  $OUTPUT"

write_archive "$OUTPUT"

file_count="$(list_archive_files | wc -l | tr -d ' ')"
file_bytes="$(wc -c < "$OUTPUT" | tr -d ' ')"

log "done: $(human_size "$file_bytes"), $file_count paths"
case "$FORMAT" in
    tar.gz) log "verify: tar -tzf '$OUTPUT' | head" ;;
    zip)    log "verify: unzip -l '$OUTPUT' | head" ;;
esac
