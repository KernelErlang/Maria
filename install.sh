#!/bin/sh
# Maria's installer for Linux and macOS. One line:
#
#   curl -fsSL https://raw.githubusercontent.com/KernelErlang/Maria/main/install.sh | sh
#
# or, from a downloaded copy of the repository:   sh install.sh
#
# Options (after `| sh -s --` when piped):
#   --uninstall        remove Maria's program, launcher and shortcuts (her memories and settings are kept)
#   --ref REF          branch, tag or commit to install (default: main; env MARIA_REF)
#   --from PATH|URL    install from this folder or archive URL instead (env MARIA_SOURCE)
#   --extras LIST      optional parts: pdf, desktop, all (default: pdf on Linux, all on macOS; env MARIA_EXTRAS)
#   --no-shortcut      do not add a menu entry (Linux) or ~/Applications/Maria.app (macOS)
#   --no-modify-path   do not add the launcher's folder to PATH in your shell's startup file
#   --launch           start Maria when the installation is done
#
# Where things go (each can be changed by the environment variable named):
#   program      ~/.local/share/maria-app         MARIA_INSTALL_DIR  (a private Python environment)
#   launcher     ~/.local/bin/maria               MARIA_BIN_DIR
#   her data     ~/.config/maria, ~/.local/share/maria   (never touched by this script)
#
# Running it again updates Maria in place. Nothing here needs sudo.
set -eu

REPO="${MARIA_REPO:-KernelErlang/Maria}"
REF="${MARIA_REF:-main}"
DATA_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}"
INSTALL_DIR="${MARIA_INSTALL_DIR:-$DATA_ROOT/maria-app}"
BIN_DIR="${MARIA_BIN_DIR:-$HOME/.local/bin}"
SOURCE="${MARIA_SOURCE:-}"
EXTRAS="${MARIA_EXTRAS:-}"
SHORTCUT=1
MODIFY_PATH=1
LAUNCH=0
ACTION=install
MARK="maria-installer"           # written into everything this script creates, so it removes only its own work

# -- speaking ---------------------------------------------------------------------------------------------------------
if [ -t 1 ]; then GOLD="$(printf '\033[38;5;179m')"; RED="$(printf '\033[38;5;167m')"; DIM="$(printf '\033[2m')"; OFF="$(printf '\033[0m')"
else GOLD=""; RED=""; DIM=""; OFF=""; fi
say()  { printf '%s\n' "${GOLD}✦${OFF} $*"; }
note() { printf '%s\n' "  ${DIM}$*${OFF}"; }
warn() { printf '%s\n' "${RED}!${OFF} $*" >&2; }
die()  { printf '%s\n' "${RED}✗ $*${OFF}" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --uninstall) ACTION=uninstall ;;
    --ref) [ $# -ge 2 ] || die "--ref needs a value"; REF="$2"; shift ;;
    --ref=*) REF="${1#*=}" ;;
    --from) [ $# -ge 2 ] || die "--from needs a value"; SOURCE="$2"; shift ;;
    --from=*) SOURCE="${1#*=}" ;;
    --extras) [ $# -ge 2 ] || die "--extras needs a value"; EXTRAS="$2"; shift ;;
    --extras=*) EXTRAS="${1#*=}" ;;
    --no-shortcut) SHORTCUT=0 ;;
    --no-modify-path) MODIFY_PATH=0 ;;
    --launch) LAUNCH=1 ;;
    -h|--help) if [ -f "$0" ]; then sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//'
               else echo "Options: --uninstall --ref REF --from PATH|URL --extras LIST --no-shortcut --no-modify-path --launch"; fi
               exit 0 ;;
    *) die "Unknown option: $1 (try --help)" ;;
  esac
  shift
done

case "$(uname -s)" in
  Darwin) OS=mac ;;
  Linux) OS=linux ;;
  *) die "This installer is for Linux and macOS. On Windows, use install.ps1 (see the README)." ;;
esac
[ -n "$EXTRAS" ] || { [ "$OS" = mac ] && EXTRAS=all || EXTRAS=pdf; }
case "$EXTRAS" in *[!a-z,]*) die "--extras takes names such as pdf,desktop or all" ;; esac

VENV="$INSTALL_DIR/venv"
SHIM="$BIN_DIR/maria"
DESKTOP_FILE="$DATA_ROOT/applications/maria.desktop"
APP="$HOME/Applications/Maria.app"
PATH_LINE="export PATH=\"$BIN_DIR:\$PATH\"  # $MARK"

ours() { [ -e "$1" ] && grep -q "$MARK" "$1" 2>/dev/null; }

rc_files() {
  printf '%s\n' "$HOME/.profile"
  [ -f "$HOME/.bashrc" ] && printf '%s\n' "$HOME/.bashrc"
  [ -f "$HOME/.bash_profile" ] && printf '%s\n' "$HOME/.bash_profile"
  if [ -f "$HOME/.zshrc" ] || [ "${SHELL##*/}" = zsh ]; then printf '%s\n' "$HOME/.zshrc"; fi
}

forget_path_lines() {
  for rc in $(rc_files); do
    if [ -f "$rc" ] && grep -q "$MARK" "$rc"; then
      grep -v "$MARK" "$rc" > "$rc.maria-tmp" || true
      cat "$rc.maria-tmp" > "$rc" && rm -f "$rc.maria-tmp"     # cat keeps the file's owner and permissions
      note "PATH line removed from $rc"
    fi
  done
}

# -- uninstall ----------------------------------------------------------------------------------------------------------
if [ "$ACTION" = uninstall ]; then
  say "Letting Maria go from this machine…"
  if [ -x "$VENV/bin/maria" ]; then "$VENV/bin/maria" stop >/dev/null 2>&1 || true; fi
  if ours "$SHIM"; then rm -f "$SHIM"; note "removed $SHIM"; fi
  if ours "$DESKTOP_FILE"; then rm -f "$DESKTOP_FILE"; note "removed $DESKTOP_FILE"; fi
  if [ -e "$APP/Contents/Resources/.$MARK" ]; then rm -rf "$APP"; note "removed $APP"; fi
  if [ -e "$INSTALL_DIR/.$MARK" ]; then rm -rf "$INSTALL_DIR"; note "removed $INSTALL_DIR"
  elif [ -e "$INSTALL_DIR" ]; then warn "$INSTALL_DIR was not made by this installer; it was left alone."; fi
  forget_path_lines
  say "Done. Her memories and settings are kept (by default in ~/.config/maria and ~/.local/share/maria);"
  note "delete those folders yourself if you wish her to forget everything."
  exit 0
fi

# -- Python ------------------------------------------------------------------------------------------------------------
say "Preparing Maria's lodgings…"
PYTHON=""
for candidate in python3.12 python3.13 python3.11 python3.14 python3 python \
                 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
                 /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 \
                 /Library/Frameworks/Python.framework/Versions/3.12/bin/python3; do
  if command -v "$candidate" >/dev/null 2>&1 && \
     "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
    PYTHON="$(command -v "$candidate")"
    break
  fi
done
USE_UV=0
if [ -z "$PYTHON" ]; then
  if command -v uv >/dev/null 2>&1; then
    USE_UV=1
    note "No Python 3.11 or newer was found; uv will fetch one."
  else
    warn "Maria needs Python 3.11 or newer, and none was found."
    if [ "$OS" = mac ]; then
      note "Install it with Homebrew (brew install python@3.12) or from https://www.python.org/downloads/,"
    else
      note "Install it with your package manager, for example: sudo apt install python3 python3-venv"
      note "(Fedora: sudo dnf install python3; Arch: sudo pacman -S python),"
    fi
    note "or install uv (https://docs.astral.sh/uv/) and run this again: it can fetch Python for you."
    exit 1
  fi
fi

# -- where the program comes from -----------------------------------------------------------------------------------------
here=""
case "$0" in */*) here="$(cd "$(dirname "$0")" 2>/dev/null && pwd)" || here="" ;; esac
is_checkout() { [ -n "$1" ] && [ -f "$1/pyproject.toml" ] && grep -q 'name = "maria-agent"' "$1/pyproject.toml"; }
if [ -z "$SOURCE" ]; then
  if is_checkout "$here"; then SOURCE="$here"
  elif is_checkout "$(pwd)"; then SOURCE="$(pwd)"
  else SOURCE="https://github.com/$REPO/archive/$REF.tar.gz"
  fi
fi
case "$SOURCE" in
  http://*|https://*|git+*) SPEC="maria-agent @ $SOURCE"; note "from $SOURCE" ;;
  *) [ -d "$SOURCE" ] || die "No such folder: $SOURCE"
     is_checkout "$SOURCE" || die "$SOURCE does not hold Maria (no pyproject.toml for maria-agent)."
     SOURCE="$(cd "$SOURCE" && pwd)"; SPEC="$SOURCE"; note "from the folder $SOURCE" ;;
esac

# -- the private environment -------------------------------------------------------------------------------------------
mkdir -p "$INSTALL_DIR"
chmod 700 "$INSTALL_DIR" 2>/dev/null || true
printf '%s\n' "Made by Maria's installer. Remove with: sh install.sh --uninstall" > "$INSTALL_DIR/.$MARK"
if [ -x "$VENV/bin/python" ] && ! "$VENV/bin/python" -c 'import sys' >/dev/null 2>&1; then
  note "The old environment no longer runs (was Python upgraded?); building a new one."
  rm -rf "$VENV"
fi
if [ ! -x "$VENV/bin/python" ]; then
  if [ "$USE_UV" = 1 ]; then
    uv venv --quiet --python 3.12 "$VENV" || die "uv could not create Python 3.12 for Maria."
  elif ! "$PYTHON" -m venv "$VENV" >/dev/null 2>&1; then
    rm -rf "$VENV"
    warn "$PYTHON could not create a virtual environment."
    [ "$OS" = linux ] && note "On Debian or Ubuntu: sudo apt install python3-venv   (then run this again)"
    exit 1
  fi
fi

say "Gathering her things (this can take a minute)…"
pip_run() {
  if [ "$USE_UV" = 1 ]; then uv pip install --quiet --python "$VENV/bin/python" "$@"
  else "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check "$@"
  fi
}
install_core() {
  # pip skips a web address whose version is already installed, so an update would change nothing: after installing
  # (and upgrading what she needs), Maria herself is always reinstalled from the source.
  if [ "$USE_UV" = 1 ]; then pip_run --upgrade --reinstall-package maria-agent "$1"
  else pip_run --upgrade "$1" && pip_run --force-reinstall --no-deps "$1"
  fi
}
if [ "$USE_UV" = 0 ]; then pip_run --upgrade pip >/dev/null 2>&1 || true; fi
if ! install_core "$SPEC"; then
  case "$SOURCE" in
    https://github.com/*/archive/*)
      if command -v git >/dev/null 2>&1; then
        note "The archive could not be fetched (a private repository?); trying git, which can use your own login."
        SPEC="maria-agent @ git+https://github.com/$REPO.git@$REF"
        install_core "$SPEC" || die "Maria could not be installed. Is the repository reachable, and does '$REF' exist?"
      else
        die "Maria could not be downloaded. If the repository is private, download it and run: sh install.sh"
      fi ;;
    *) die "Maria could not be installed from $SOURCE." ;;
  esac
fi
# Optional parts (PDF reading, her own window) are read from Maria's own metadata and installed on their own,
# so one that cannot be built on this machine never stops the rest.
OPTIONAL="$("$VENV/bin/python" - "$EXTRAS" <<'PY'
import importlib.metadata as md, re, sys
wanted = set(sys.argv[1].split(","))
names = []
for requirement in md.requires("maria-agent") or []:
    spec, _, marker = requirement.partition(";")
    found = re.search(r'extra\s*==\s*"([^"]+)"', marker)
    if found and found.group(1) in wanted and spec.strip() not in names:
        names.append(spec.strip())
print(" ".join(names))
PY
)" || OPTIONAL=""
if [ -n "$OPTIONAL" ]; then
  # shellcheck disable=SC2086  # one word per requirement, on purpose
  pip_run --upgrade $OPTIONAL || warn "Optional parts ($OPTIONAL) could not be installed; Maria works without them."
fi
"$VENV/bin/maria" --version >/dev/null 2>&1 || die "Maria was installed but does not start; run $VENV/bin/maria --version to see why."
VERSION="$("$VENV/bin/maria" --version 2>/dev/null | tail -n 1)"

# -- the launcher --------------------------------------------------------------------------------------------------------
mkdir -p "$BIN_DIR"
if [ -e "$SHIM" ] && ! ours "$SHIM"; then
  warn "$SHIM already exists and is not Maria's launcher; it was left alone. Start her with: $VENV/bin/maria"
else
  cat > "$SHIM" <<EOF
#!/bin/sh
# $MARK: starts Maria. Run the installer again to update her, or with --uninstall to remove her.
exec "$VENV/bin/maria" "\$@"
EOF
  chmod 755 "$SHIM"
fi
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) if [ "$MODIFY_PATH" = 1 ]; then
       for rc in $(rc_files); do
         if ! { [ -f "$rc" ] && grep -q "$MARK" "$rc"; }; then
           if [ -s "$rc" ] && [ -n "$(tail -c 1 "$rc")" ]; then printf '\n' >> "$rc"; fi   # end its last line first
           printf '%s\n' "$PATH_LINE" >> "$rc"
           note "added $BIN_DIR to PATH in $rc"
         fi
       done
       NEW_SHELL=1
     else
       note "$BIN_DIR is not on your PATH; add it, or start Maria with $SHIM"
     fi ;;
esac

# -- shortcuts ----------------------------------------------------------------------------------------------------------
ICON_SRC="$("$VENV/bin/python" -c 'import maria, pathlib; print(pathlib.Path(maria.__file__).parent / "static" / "art" / "icon-512.png")' 2>/dev/null || true)"
if [ "$SHORTCUT" = 1 ] && [ "$OS" = linux ]; then
  [ -f "$ICON_SRC" ] && cp "$ICON_SRC" "$INSTALL_DIR/maria.png"
  mkdir -p "$(dirname "$DESKTOP_FILE")"
  cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Maria
GenericName=AI companion
Comment=A private, local-first AI companion
Exec="$VENV/bin/maria"
Icon=$INSTALL_DIR/maria.png
Terminal=false
Categories=Utility;Office;
Keywords=AI;assistant;chat;LLM;
StartupNotify=false
Actions=Rest;
X-Maria-Installer=$MARK

[Desktop Action Rest]
Name=Let her rest (stop Maria)
Exec="$VENV/bin/maria" stop
EOF
  chmod 644 "$DESKTOP_FILE"
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$(dirname "$DESKTOP_FILE")" 2>/dev/null || true
  note "added Maria to your applications menu"
fi
if [ "$SHORTCUT" = 1 ] && [ "$OS" = mac ]; then
  if [ -e "$APP" ] && [ ! -e "$APP/Contents/Resources/.$MARK" ]; then
    warn "$APP exists and was not made by this installer; it was left alone."
  else
    rm -rf "$APP"
    mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
    : > "$APP/Contents/Resources/.$MARK"
    cat > "$APP/Contents/MacOS/Maria" <<EOF
#!/bin/sh
# $MARK: opens Maria in her own window. Closing the window (or "Let her rest") stops her.
exec "$VENV/bin/maria" serve --desktop
EOF
    chmod 755 "$APP/Contents/MacOS/Maria"
    cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Maria</string>
  <key>CFBundleDisplayName</key><string>Maria</string>
  <key>CFBundleIdentifier</key><string>local.maria.companion</string>
  <key>CFBundleExecutable</key><string>Maria</string>
  <key>CFBundleIconFile</key><string>maria</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>${VERSION#maria }</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
    if [ -f "$ICON_SRC" ] && command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
      set_dir="$(mktemp -d)/maria.iconset"; mkdir -p "$set_dir"
      for size in 16 32 128 256 512; do
        sips -z "$size" "$size" "$ICON_SRC" --out "$set_dir/icon_${size}x${size}.png" >/dev/null 2>&1 || true
        double=$((size * 2)); [ "$double" -le 512 ] && sips -z "$double" "$double" "$ICON_SRC" --out "$set_dir/icon_${size}x${size}@2x.png" >/dev/null 2>&1 || true
      done
      iconutil -c icns "$set_dir" -o "$APP/Contents/Resources/maria.icns" >/dev/null 2>&1 || true
      rm -rf "$(dirname "$set_dir")"
    fi
    touch "$APP"
    note "added $APP (find it in Launchpad or Spotlight)"
  fi
fi

say "Maria ${VERSION#maria } is installed."
if [ "${NEW_SHELL:-0}" = 1 ]; then note "Open a new terminal (so it finds the maria command), then type: maria"
else note "Start her with: maria"; fi
[ "$SHORTCUT" = 1 ] && note "or open Maria from your applications."
note "Update: run this installer again.   Remove: sh install.sh --uninstall"

if [ "$LAUNCH" = 1 ]; then
  say "Waking her…"
  if [ "$OS" = mac ] && [ -d "$APP" ]; then open "$APP"
  else nohup "$VENV/bin/maria" >/dev/null 2>&1 &
  fi
fi
