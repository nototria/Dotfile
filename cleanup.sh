#!/usr/bin/env bash
# Retire files from the old Zsh installer. Never uninstall a login shell.
set -euo pipefail
umask 077

usage() {
  echo "Usage: bash cleanup.sh [--dry-run | --apply]"
  echo "Preview by default. --apply moves matching files into a private backup."
}

[[ $# -le 1 ]] || { usage >&2; exit 2; }
case "${1:---dry-run}" in
  --dry-run) apply=0 ;;
  --apply) apply=1 ;;
  --help|-h) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

[[ "$HOME" == /* && "$HOME" != / ]] || { echo "Invalid HOME." >&2; exit 1; }
repo="${DOTFILES_DIR:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)}"
backup=
archive() {
  local file="$1" state
  if [[ "$apply" == 0 ]]; then
    printf 'Would archive %s\n' "$file"
    return
  fi
  if [[ -z "$backup" ]]; then
    state="${XDG_STATE_HOME:-$HOME/.local/state}/dotfiles"
    mkdir -p "$state"
    backup="$(mktemp -d "$state/zsh.XXXXXXXX")"
    printf 'Backup directory: %s\n' "$backup"
  fi
  mv "$file" "$backup/"
  printf 'Archived %s\n' "$file"
}

rc="$HOME/.zshrc"
managed_zshrc() {
  local link revision
  if [[ -L "$rc" ]]; then
    # A checkout update can leave Stow's link dangling. Compare its parent directory.
    link="$(readlink "$rc")" || return 1
    [[ "$link" == /* ]] || link="$HOME/$link"
    [[ "${link##*/}" == .zshrc && "${link%/*}" -ef "$repo" ]]
  elif [[ -f "$rc" && ! "$rc" -ef "$repo/.zshrc" ]]; then
    if [[ -f "$repo/.zshrc" ]]; then
      cmp -s "$rc" "$repo/.zshrc"
    else
      # Retire a copied file only if it exactly matches the last tracked version.
      revision="$(git -C "$repo" log -1 --format=%H --diff-filter=AM -- .zshrc 2>/dev/null)" || return 1
      [[ -n "$revision" ]] && git -C "$repo" show "$revision:.zshrc" | cmp -s - "$rc"
    fi
  else
    return 1
  fi
}

# An independent startup file may still load the plugins. Keep it and its dependencies.
if managed_zshrc; then
  archive "$rc"
elif [[ -e "$rc" || -L "$rc" ]]; then
  echo "Keeping unrelated ~/.zshrc and its supporting files."
  exit 0
fi

omz="$HOME/.oh-my-zsh"
if [[ ! -L "$omz" && -f "$omz/oh-my-zsh.sh" && -d "$omz/.git" ]]; then
  origin="$(git -C "$omz" config --get remote.origin.url || true)"
  case "${origin%.git}" in
    https://github.com/ohmyzsh/ohmyzsh|git@github.com:ohmyzsh/ohmyzsh) archive "$omz" ;;
  esac
fi

fzf="$HOME/.fzf.zsh"
if [[ -f "$fzf" && ! -L "$fzf" ]] && grep -qx '# Setup fzf' "$fzf"; then
  archive "$fzf"
fi

for cache in "$HOME"/.zcompdump "$HOME"/.zcompdump-*; do
  [[ -f "$cache" && ! -L "$cache" && "$cache" != *.zwc ]] || continue
  head -n 1 "$cache" | grep -q '^#files: [0-9]' || continue
  archive "$cache"
  if [[ -f "$cache.zwc" && ! -L "$cache.zwc" ]]; then
    archive "$cache.zwc"
  fi
done

if [[ "$apply" == 0 ]]; then
  echo "Preview only. Run bash cleanup.sh --apply to archive these files."
elif [[ -z "$backup" ]]; then
  echo "No matching Zsh files."
fi
