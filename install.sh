#!/usr/bin/env bash

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DOTFILES_DIR="${DOTFILES_DIR:-$SCRIPT_DIR}"
INSTALL_HOME="$HOME"
OS="$(uname -s)"
ARCH="$(uname -m)"

msg() { printf '%s\n' "$*"; }
die() { msg "ERROR: $*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

run_as_root() {
  if [[ "$EUID" -eq 0 ]]; then
    "$@"
  else
    have sudo || die "sudo is required to install system packages."
    sudo "$@"
  fi
}

download() {
  curl --fail --location --silent --show-error --retry 3 --connect-timeout 30 \
    --output "$2" "$1"
}

detect_platform() {
  case "$OS" in
    Linux) PLATFORM=linux ;;
    Darwin) PLATFORM=macos ;;
    *) die "Unsupported OS: $OS (expected Linux or macOS)." ;;
  esac
  case "$ARCH" in
    x86_64|amd64) CPU=x86_64 ;;
    aarch64|arm64) CPU=arm64 ;;
    *) die "Unsupported architecture: $ARCH (expected x86_64 or arm64)." ;;
  esac
}

setup_package_manager() {
  if [[ "$OS" == Darwin ]]; then
    if ! have brew; then
      if [[ -x /opt/homebrew/bin/brew ]]; then
        eval "$(/opt/homebrew/bin/brew shellenv)"
      elif [[ -x /usr/local/bin/brew ]]; then
        eval "$(/usr/local/bin/brew shellenv)"
      else
        download https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh "$WORK_DIR/homebrew.sh"
        /bin/bash "$WORK_DIR/homebrew.sh"
        if [[ -x /opt/homebrew/bin/brew ]]; then
          eval "$(/opt/homebrew/bin/brew shellenv)"
        elif [[ -x /usr/local/bin/brew ]]; then
          eval "$(/usr/local/bin/brew shellenv)"
        fi
      fi
    fi
    have brew || die "Homebrew installation failed."
    PACKAGE_MANAGER=brew
  elif have apt-get; then
    PACKAGE_MANAGER=apt
  elif have pacman; then
    PACKAGE_MANAGER=pacman
  elif have dnf; then
    PACKAGE_MANAGER=dnf
  else
    die "Unsupported Linux package manager (expected apt-get, pacman, or dnf)."
  fi
}

install_package() {
  local pkg="$1"
  msg "Installing package: $pkg"
  case "$PACKAGE_MANAGER" in
    apt)
      if [[ "${_APT_UPDATED:-0}" != 1 ]]; then
        run_as_root apt-get update
        _APT_UPDATED=1
      fi
      run_as_root apt-get install -y "$pkg"
      ;;
    pacman) run_as_root pacman -S --noconfirm --needed "$pkg" ;;
    dnf) run_as_root dnf install -y "$pkg" ;;
    brew)
      [[ "$pkg" != npm ]] || pkg=node
      if ! brew list --formula "$pkg" >/dev/null 2>&1; then
        brew install "$pkg"
      fi
      ;;
    *) die "Package manager has not been initialized." ;;
  esac
}

read_list() {
  local line
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%%#*}"
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [[ -z "$line" ]] || printf '%s\n' "$line"
  done < "$1"
}

ensure_dependencies() {
  local pkg req="$DOTFILES_DIR/requirements.txt"
  [[ -f "$req" ]] || die "Missing $req"
  while IFS= read -r pkg; do
    install_package "$pkg"
  done < <(read_list "$req")

  case "$PACKAGE_MANAGER" in
    apt) install_package build-essential ;;
    pacman) install_package base-devel ;;
    dnf)
      install_package gcc
      install_package gcc-c++
      install_package make
      ;;
    brew) xcrun --find clang >/dev/null ;;
  esac
  if [[ "$OS" == Linux ]]; then
    install_package fontconfig
  fi
}

download_release_asset() {
  local repo="$1" version="$2" asset="$3" destination="$4"
  local endpoint=latest metadata url digest actual
  [[ "$version" == latest ]] || endpoint="tags/$version"
  metadata="$(mktemp "$WORK_DIR/release.XXXXXX")"
  download "https://api.github.com/repos/$repo/releases/$endpoint" "$metadata"
  url="$(jq -er --arg name "$asset" '.assets[] | select(.name == $name) | .browser_download_url' "$metadata")" \
    || die "Release $version has no download for $asset."
  digest="$(jq -er --arg name "$asset" '.assets[] | select(.name == $name) | .digest' "$metadata")" \
    || die "No SHA-256 digest for $asset. Use a recent release."
  [[ "$digest" =~ ^sha256:[[:xdigit:]]{64}$ ]] || die "No SHA-256 digest for $asset. Use a recent release."
  download "$url" "$destination"
  if have sha256sum; then
    actual="$(sha256sum "$destination")"
  else
    actual="$(shasum -a 256 "$destination")"
  fi
  [[ "${actual%% *}" == "${digest#sha256:}" ]] || die "Checksum mismatch for $asset."
}

install_neovim() (
  # Bash 3.2 drops function locals before running the subshell's EXIT trap.
  # Keep cleanup paths in this subshell's scope, isolated from the caller.
  local asset="nvim-$PLATFORM-$CPU"
  mkdir -p "$INSTALL_HOME/.local/bin" "$INSTALL_HOME/.local/opt"
  [[ ! -d "$INSTALL_HOME/.local/bin/nvim" ]] || die "$INSTALL_HOME/.local/bin/nvim is a directory. Move it before installing."
  staging="$(mktemp -d "$INSTALL_HOME/.local/opt/nvim.XXXXXX")"
  # Retain the old installation until the replacement has passed its runtime check.
  trap 'rm -rf -- "$staging"' EXIT
  download_release_asset neovim/neovim "${NVIM_VERSION:-latest}" "$asset.tar.gz" "$staging/nvim.tar.gz"
  tar -xzf "$staging/nvim.tar.gz" -C "$staging"
  "$staging/$asset/bin/nvim" --version
  rm -- "$staging/nvim.tar.gz"
  link="$(mktemp -d "$INSTALL_HOME/.local/bin/.nvim-link.XXXXXX")"
  trap 'rm -rf -- "$staging" "$link"' EXIT
  ln -s "$staging/$asset/bin/nvim" "$link/nvim"
  mv -f "$link/nvim" "$INSTALL_HOME/.local/bin/nvim"
  trap 'rm -rf -- "$link"' EXIT
  msg "Neovim installed at $INSTALL_HOME/.local/bin/nvim"
)

install_tree_sitter() (
  local tree_cpu="$CPU"
  [[ "$tree_cpu" != x86_64 ]] || tree_cpu=x64
  staging="$(mktemp -d "$INSTALL_HOME/.local/bin/.tree-sitter.XXXXXX")"
  trap 'rm -rf -- "$staging"' EXIT
  download_release_asset tree-sitter/tree-sitter "${TREE_SITTER_VERSION:-latest}" \
    "tree-sitter-$PLATFORM-$tree_cpu.gz" "$staging/tree-sitter.gz"
  gzip -dc "$staging/tree-sitter.gz" > "$staging/tree-sitter"
  chmod +x "$staging/tree-sitter"
  "$staging/tree-sitter" --version
  [[ ! -d "$INSTALL_HOME/.local/bin/tree-sitter" ]] || die "$INSTALL_HOME/.local/bin/tree-sitter is a directory."
  mv -f "$staging/tree-sitter" "$INSTALL_HOME/.local/bin/tree-sitter"
)

clone_if_missing() {
  local repo="$1" destination="$2"
  if [[ -d "$destination/.git" ]]; then
    msg "Already installed: $destination"
  elif [[ -e "$destination" || -L "$destination" ]]; then
    die "$destination exists but is not a Git checkout. Move it before retrying."
  else
    mkdir -p "$(dirname "$destination")"
    git clone --depth 1 "$repo" "$destination"
  fi
}

install_ghostty() {
  # Linux installations include headless SSH servers.
  [[ "$OS" == Darwin ]] || return 0
  [[ ! -d /Applications/Ghostty.app && ! -d "$INSTALL_HOME/Applications/Ghostty.app" ]] || return 0
  brew install --cask ghostty
}

install_fzf() {
  if [[ "$OS" == Darwin ]]; then
    install_package fzf
    return
  fi
  if have fzf && fzf --fish >/dev/null 2>&1; then
    msg "Using existing fzf with fish bindings."
    return
  fi
  clone_if_missing https://github.com/junegunn/fzf.git "$INSTALL_HOME/.fzf"
  # The Fish config loads the bindings. Don't let fzf generate a competing config.
  "$INSTALL_HOME/.fzf/install" --bin
}

install_tmux_plugins() {
  local plugin dir="$INSTALL_HOME/.tmux/plugins"
  mkdir -p "$dir"
  [[ -w "$dir" ]] || die "Cannot install tmux plugins. Check ownership of $dir."
  # Install on headless machines without starting a server or restoring sessions.
  for plugin in tmux-plugins/tpm tmux-plugins/tmux-resurrect nordtheme/tmux \
                christoomey/vim-tmux-navigator tmux-plugins/tmux-continuum; do
    clone_if_missing "https://github.com/$plugin.git" "$dir/${plugin##*/}"
  done
}

install_nerd_fonts() {
  local font fonts_dir
  if [[ "$OS" == Darwin ]]; then
    fonts_dir="$INSTALL_HOME/Library/Fonts"
  else
    fonts_dir="${XDG_DATA_HOME:-$INSTALL_HOME/.local/share}/fonts"
  fi
  for font in JetBrainsMono Meslo; do
    if [[ -f "$fonts_dir/$font/.dotfiles-installed" ]]; then
      continue
    fi
    download "https://github.com/ryanoasis/nerd-fonts/releases/latest/download/$font.zip" "$WORK_DIR/$font.zip"
    mkdir -p "$fonts_dir/$font"
    unzip -oq "$WORK_DIR/$font.zip" -d "$fonts_dir/$font"
    touch "$fonts_dir/$font/.dotfiles-installed"
  done
  if [[ "$OS" == Linux ]]; then
    fc-cache -f "$fonts_dir"
  fi
}

stow_dotfiles() {
  # Avoid folding ~/.config into a symlink that captures unrelated application data.
  stow --dir="$DOTFILES_DIR" --target="$INSTALL_HOME" --no-folding "$@" --stow .
}

change_shell_to_fish() {
  [[ "${CHANGE_SHELL:-0}" == 1 ]] || return 0
  local shell_path username current_shell
  shell_path="$(command -v fish)"
  username="$(id -un)"
  if [[ "$OS" == Linux ]]; then
    current_shell="$(getent passwd "$username" | cut -d: -f7)"
  else
    current_shell="$(dscl . -read "/Users/$username" UserShell | awk '{print $2}')"
  fi
  [[ "$current_shell" != "$shell_path" ]] || return 0
  if ! grep -Fxq "$shell_path" /etc/shells; then
    case "$shell_path" in
      /usr/bin/fish|/bin/fish|/usr/local/bin/fish|/opt/homebrew/bin/fish)
        printf '%s\n' "$shell_path" | run_as_root tee -a /etc/shells >/dev/null ;;
      *) die "$shell_path must be registered in /etc/shells before running chsh." ;;
    esac
  fi
  chsh -s "$shell_path" "$username"
}

main() {
  [[ "$#" -eq 0 ]] || die "Usage: bash install.sh (see README.md for environment options)."
  detect_platform
  DOTFILES_DIR="$(cd -- "$DOTFILES_DIR" && pwd)"
  [[ -f "$DOTFILES_DIR/.stow-local-ignore" ]] || die "Missing .stow-local-ignore in $DOTFILES_DIR"
  LOG_FILE="${LOG_FILE:-$INSTALL_HOME/install.log}"
  : >> "$LOG_FILE"
  exec > >(tee -a "$LOG_FILE") 2>&1
  WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dotfiles-install.XXXXXX")"
  trap 'rm -rf -- "$WORK_DIR"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  msg "Installing dotfiles: OS=$OS ARCH=$ARCH DOTFILES_DIR=$DOTFILES_DIR"

  setup_package_manager
  ensure_dependencies
  stow_dotfiles --simulate || die "Dotfile conflicts found. Back up and move the conflicting files, then rerun."
  install_ghostty
  mkdir -p "$INSTALL_HOME/.local/bin"
  export PATH="$INSTALL_HOME/.local/bin:$PATH"
  install_neovim
  install_tree_sitter
  install_fzf
  install_tmux_plugins
  install_nerd_fonts
  stow_dotfiles
  change_shell_to_fish
  msg "Installation complete. Restart your shell. Log: $LOG_FILE"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  set -euo pipefail
  main "$@"
fi
