#!/usr/bin/env bash
# One entry point for everything: Linux, WSL, macOS, and Git Bash on Windows.
# (In Windows PowerShell, run.ps1 takes the same commands.)
#
# Test one website, start to finish (see web.sh and app.sh):
#   ./web.sh gitea                       the website: sign in if needed, run the journeys, save the memory
#   ./app.sh gitea                       the Android app: find it, sign in if needed, run, compare
#   ./run.sh sites                       the websites that can be tested
#
#   ./run.sh setup-tools                 Python environment, browser and Gitea (once)
#   ./run.sh doctor                      what is installed and what is still missing
#   ./run.sh demo                        full self-check: no LLM key, no Android device needed
#   ./run.sh test-code                   the unit tests
#
#   ./run.sh bootstrap                   build the test server and snapshot it
#   ./run.sh setup --platform web        sign in on the web once
#   ./run.sh setup --platform android    sign in on the Android app once
#   ./run.sh learn                       run the journeys on the web; store them in memory
#   ./run.sh test --target android       run them on the Android app and compare
#   ./run.sh watch                       follow the live log of the newest run (another window)
#
# Any other arguments go straight to the tool: ./run.sh --help
#
# In WSL, with this folder on a Windows drive (/mnt/c/...):
#   - the Linux Python environment and the test server's data live on the Linux disk
#     (~/.local/share/parity), because SQLite needs real file locks and the Windows
#     environment in .venv must not be overwritten; results stay in ./results;
#   - Windows' adb.exe and emulator.exe are used through WSL interop, so the Windows
#     emulator is driven directly (mirrored networking shares 127.0.0.1 both ways).

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export PARITY_ROOT="$PWD"
export PYTHONPATH=src
export PYTHONUTF8=1
export PYTHONUNBUFFERED=1  # every log line appears at once, also through pipes and Git Bash's terminal

# Git Bash on Windows: the same Windows Python environment, saved sign-ins (.parity) and tools
# as run.ps1, so a run started here and one started in PowerShell share everything.
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*)
    if [ "${1:-}" = "setup-tools" ]; then
      exec powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(pwd -W)/run.ps1" setup-tools
    fi
    PARITY_ROOT="$(pwd -W)"  # C:/Users/..., a path Windows Python understands
    export PARITY_ROOT
    win_local="$(cygpath -u "${LOCALAPPDATA:-$HOME/AppData/Local}")"
    sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
    if [ -n "$sdk" ]; then sdk="$(cygpath -u "$sdk")"; else sdk="$win_local/Android/Sdk"; fi
    export PATH="$win_local/Programs/gitea:$sdk/platform-tools:$sdk/emulator:$PATH"
    PYTHON="$PWD/.venv/Scripts/python.exe"
    if [ ! -x "$PYTHON" ]; then
      echo "error: the Python environment is missing (.venv). Run: ./run.sh setup-tools" >&2
      exit 3
    fi
    if [ "${1:-}" = "test-code" ]; then
      shift
      exec "$PYTHON" -m pytest -p no:cacheprovider "$@"
    fi
    exec "$PYTHON" -m parity "$@"
    ;;
esac

GITEA_VERSION="28.3.0"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/parity"
TOOLS_BIN="$DATA_HOME/bin"
export PATH="$TOOLS_BIN:$PATH"

IS_WSL=0
if grep -qi microsoft /proc/version 2>/dev/null; then IS_WSL=1; fi
ON_WINDOWS_DRIVE=0
case "$PWD" in /mnt/[a-z]/*) ON_WINDOWS_DRIVE=1 ;; esac

if [ -z "${PARITY_VENV:-}" ]; then
  if [ "$ON_WINDOWS_DRIVE" = 1 ]; then PARITY_VENV="$DATA_HOME/venv"; else PARITY_VENV="$PWD/.venv"; fi
fi
if [ "$ON_WINDOWS_DRIVE" = 1 ] && [ -z "${PARITY_STATE:-}" ]; then
  export PARITY_STATE="$DATA_HOME/state"
fi
PYTHON="$PARITY_VENV/bin/python"

# WSL: use the Windows Android SDK through interop, and make %LOCALAPPDATA% in service.toml work.
wsl_windows_tools() {
  [ "$IS_WSL" = 1 ] || return 0
  local cache="$DATA_HOME/windows-localappdata" win_local=""
  if [ -s "$cache" ]; then
    win_local=$(cat "$cache")
  else
    win_local=$( (cd /mnt/c 2>/dev/null && cmd.exe /c "echo %LOCALAPPDATA%" 2>/dev/null) | tr -d '\r' || true)
    if [ -n "$win_local" ] && [ "$win_local" != "%LOCALAPPDATA%" ]; then
      mkdir -p "$DATA_HOME" && printf '%s' "$win_local" > "$cache"
    fi
  fi
  [ -n "$win_local" ] || return 0
  local local_dir sdk
  local_dir=$(wslpath -u "$win_local")
  export LOCALAPPDATA="$local_dir"
  sdk="${ANDROID_SDK_WINDOWS:-$local_dir/Android/Sdk}"
  mkdir -p "$TOOLS_BIN"
  [ -f "$sdk/platform-tools/adb.exe" ] && ln -sf "$sdk/platform-tools/adb.exe" "$TOOLS_BIN/adb"
  [ -f "$sdk/emulator/emulator.exe" ] && ln -sf "$sdk/emulator/emulator.exe" "$TOOLS_BIN/emulator"
  return 0
}

install_gitea() {
  if command -v gitea >/dev/null; then return 0; fi
  if [ "$(uname -s)" = "Darwin" ]; then
    echo "note: install the Gitea server with: brew install gitea"
    return 0
  fi
  local arch file url tmp
  case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    aarch64 | arm64) arch=arm64 ;;
    *) echo "error: no Gitea build for $(uname -m); install gitea yourself" >&2; return 3 ;;
  esac
  file="gitea-$GITEA_VERSION-linux-$arch"
  url="https://github.com/go-gitea/gitea/releases/download/v$GITEA_VERSION/$file"
  tmp=$(mktemp -d)
  echo "Downloading Gitea $GITEA_VERSION ($arch) and checking its SHA-256"
  curl -fsSL -o "$tmp/$file" "$url"
  curl -fsSL -o "$tmp/$file.sha256" "$url.sha256"
  if ! (cd "$tmp" && sha256sum -c "$file.sha256" >/dev/null); then
    rm -rf "$tmp"
    echo "error: the Gitea download does not match its checksum; nothing was installed" >&2
    return 3
  fi
  mkdir -p "$TOOLS_BIN"
  install -m 755 "$tmp/$file" "$TOOLS_BIN/gitea"
  rm -rf "$tmp"
  echo "Installed $("$TOOLS_BIN/gitea" --version | head -1) in $TOOLS_BIN"
}

check_chromium() {
  local probe='from playwright.sync_api import sync_playwright
p = sync_playwright().start()
try:
    p.chromium.launch().close()
finally:
    p.stop()'
  local output
  if output=$("$PYTHON" -c "$probe" 2>&1); then
    echo "Chromium starts."
    return 0
  fi
  echo
  echo "Chromium cannot start yet. The system is missing libraries it needs:"
  echo "$output" | grep -iE "missing|lib[a-z0-9_.+-]+\.so|apt-get|install" | head -12 || true
  echo
  echo "Install them once (asks for your password), then run ./run.sh setup-tools again:"
  echo "  sudo apt-get update && sudo apt-get install -y libnss3 libnspr4 libasound2t64"
  echo "or, for the full list Playwright knows about:"
  echo "  sudo $PYTHON -m playwright install-deps chromium"
  return 0
}

setup_tools() {
  if ! command -v python3 >/dev/null; then
    echo "error: python3 is required (3.11 or newer)" >&2
    exit 3
  fi
  mkdir -p "$(dirname "$PARITY_VENV")"
  [ -x "$PYTHON" ] || python3 -m venv "$PARITY_VENV"
  "$PYTHON" -m pip install --quiet --upgrade pip
  "$PYTHON" -m pip install --quiet playwright anthropic openai pytest pillow
  "$PYTHON" -m playwright install chromium
  if [ ! -e .env ]; then
    cp .env.example .env
    chmod 600 .env
    echo "Created .env. Put your LLM settings there."
  fi
  install_gitea
  wsl_windows_tools
  check_chromium
  echo "Python environment: $PARITY_VENV"
  [ -n "${PARITY_STATE:-}" ] && echo "Test server data: $PARITY_STATE"
  echo "Tools are ready. Next: ./run.sh doctor"
}

if [ "${1:-}" = "setup-tools" ]; then
  setup_tools
  exit 0
fi

if [ ! -x "$PYTHON" ]; then
  echo "error: the Python environment is missing ($PARITY_VENV). Run: ./run.sh setup-tools" >&2
  exit 3
fi

wsl_windows_tools

if [ "${1:-}" = "test-code" ]; then
  shift
  exec "$PYTHON" -m pytest -p no:cacheprovider "$@"
fi

exec "$PYTHON" -m parity "$@"
