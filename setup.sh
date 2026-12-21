#!/usr/bin/env sh
# Developer AI Tools Setup for Linux & macOS
set -eu

SOURCE="$0"
case "$SOURCE" in
    *[/]*) ;;
    *) SOURCE="$(command -v -- "$SOURCE" 2>/dev/null || printf '%s\n' "$SOURCE")" ;;
esac
while [ -L "$SOURCE" ]; do
    DIR="$(cd -P -- "$(dirname -- "$SOURCE")" && pwd)"
    TARGET="$(readlink "$SOURCE")"
    case "$TARGET" in
        [/]*) SOURCE="$TARGET" ;;
        *) SOURCE="$DIR/$TARGET" ;;
    esac
done
SCRIPT_DIR="$(cd -P -- "$(dirname -- "$SOURCE")" && pwd)"
CONFIGURATOR="-m adt.sync.configure"

run_py() {
    if command -v uv >/dev/null 2>&1; then
        PYTHONPATH="$SCRIPT_DIR/src${PYTHONPATH:+:$PYTHONPATH}" uv run --no-project PYTHONPATH="$SCRIPT_DIR/src${PYTHONPATH:+:$PYTHONPATH}" python "$@"
    elif command -v python3 >/dev/null 2>&1; then
        PYTHONPATH="$SCRIPT_DIR/src${PYTHONPATH:+:$PYTHONPATH}" python3 "$@"
    elif command -v python >/dev/null 2>&1; then
        PYTHONPATH="$SCRIPT_DIR/src${PYTHONPATH:+:$PYTHONPATH}" python "$@"
    else
        echo "[!] ERROR: Neither uv nor Python 3 was found in your PATH." >&2
        exit 1
    fi
}

install_shortcuts() {
    mkdir -p "$HOME/.local/bin"
    # Batch chmod and ln calls to minimize subshell/fork overhead on Windows Git Bash.
    set --
    chmod_targets=""
    for cmd_file in "$SCRIPT_DIR/bin/"*; do
        [ -f "$cmd_file" ] || continue
        cmd_name="${cmd_file##*/}"
        case "$cmd_name" in
            *.cmd) continue ;;
        esac
        if [ ! -x "$cmd_file" ]; then
            chmod +x "$cmd_file" 2>/dev/null || chmod_targets="warn"
        fi
        set -- "$@" "$cmd_file"
    done
    if [ "$chmod_targets" = "warn" ]; then
        echo "[!] Warning: could not mark one or more bin launchers executable" >&2
    fi
    if [ "$#" -gt 0 ]; then
        ln -sf "$@" "$HOME/.local/bin/"
    fi
    echo "[OK] Symlinks created in $HOME/.local/bin/ (ensure ~/.local/bin is in your PATH)."
}

SHORTCUTS_ONLY=0
NO_VULTURE=0
NO_SHORTCUTS=0
MODE=""

while [ "$#" -gt 0 ]; do
    case "$1" in
        --shortcuts-only) SHORTCUTS_ONLY=1 ;;
        --no-vulture) NO_VULTURE=1 ;;
        --no-shortcuts) NO_SHORTCUTS=1 ;;
        --mode)
            shift
            MODE="${1:-}"
            ;;
        -h|--help)
            echo "Usage: setup.sh [--mode 1|2|3] [--shortcuts-only] [--no-vulture] [--no-shortcuts]"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 1
            ;;
    esac
    shift
done

if [ "$SHORTCUTS_ONLY" -eq 1 ]; then
    install_shortcuts
    exit 0
fi

echo "Developer AI Tools Setup (Linux/macOS)"
echo "Repo directory: $SCRIPT_DIR"
echo ""

if [ -z "$MODE" ]; then
    echo "Choose configuration mode:"
    echo "  [1] Guided Interactive Setup (Recommended: choose tools, scope, and review plan)"
    echo "  [2] Configure ALL AI Tools globally (previews plan before applying)"
    echo "  [3] Configure Claude Code only globally (previews plan before applying)"
    printf "Select option [1, 2, or 3, default 1]: "
    read -r MODE || MODE="1"
    MODE="${MODE:-1}"
fi

case "$MODE" in
    2) run_py "$CONFIGURATOR" --tools all --scope global --action append ;;
    3) run_py "$CONFIGURATOR" --tools claude --scope global --action append ;;
    *) run_py "$CONFIGURATOR" ;;
esac

if [ "$NO_VULTURE" -eq 0 ]; then
    printf "[?] Install optional 'vulture' package? [y/N]: "
    read -r inst_vulture || inst_vulture="n"
    case "$inst_vulture" in
        [Yy]*)
            if command -v uv >/dev/null 2>&1; then
                uv tool install vulture || echo "[!] Could not install vulture automatically."
            elif command -v pip3 >/dev/null 2>&1; then
                pip3 install vulture || echo "[!] Could not install vulture automatically."
            else
                echo "[=] Skipped vulture installation (uv/pip3 unavailable)."
            fi
            ;;
        *) echo "[=] Skipped vulture installation." ;;
    esac
fi

if [ "$NO_SHORTCUTS" -eq 0 ]; then
    printf "[?] Install global shortcuts into ~/.local/bin? [Y/n]: "
    read -r inst_shortcuts || inst_shortcuts="y"
    case "$inst_shortcuts" in
        [Nn]*) echo "[=] Skipped global shortcuts." ;;
        *) install_shortcuts ;;
    esac
fi

echo ""
echo "Setup finished. Selected AI tools configured."
