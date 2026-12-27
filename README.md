# Dotfiles

Run from a checkout using your normal user account:

```sh
bash install.sh
```

Supports Debian/Ubuntu (`apt-get`), Arch (`pacman`), Fedora (`dnf`), and macOS
(`brew`) on x86_64 and ARM64. The script uses Bash 3.2-compatible syntax.
System packages use sudo when needed; user tools and configuration stay in your
home directory. Homebrew is installed if missing on macOS.

Neovim uses the same [official release archive method](https://github.com/neovim/neovim/blob/master/INSTALL.md#install-from-download)
on both operating systems. Neovim and the Tree-sitter CLI are installed into
`~/.local/bin` after verifying GitHub's SHA-256 digest and running `--version`.
The existing binaries remain available if download, verification, extraction, or
the runtime check fails. Older Neovim directories in `~/.local/opt/nvim.*` are
retained for rollback. Official binaries require a compatible OS runtime;
unsupported systems fail the runtime check before replacement.

The installer sets up fish, fzf, zoxide, tmux and its plugins, JetBrains Mono
and Meslo Nerd Fonts, and compiler dependencies for Tree-sitter. Neovim installs
its editor plugins on first launch. Fish puts `~/.local/bin` first in `PATH`.
macOS uses Homebrew for fzf and Ghostty. On Linux, the installer reuses fzf
if it supports `fzf --fish`. Otherwise it installs fzf in `~/.fzf`.

tmux uses `tmux-256color` when available and falls back to `screen-256color`.
Continuum saves the session layout every 15 minutes while a client is attached.
It restores the last layout when a new tmux server starts. Press `Ctrl+B` then
`Ctrl+S` to save manually, or `Ctrl+B` then `Ctrl+R` to restore.

Stow links `.tmux.conf` and the fish, Ghostty, Neovim and Alacritty configuration.
New installations link individual files, keeping `~/.config` a real directory.
Existing directory symlinks are preserved. Other application data, repository
metadata, and installer files are excluded by `.stow-local-ignore`.
Conflicts stop installation without overwriting existing configuration; back up
and move the reported files before retrying. Keep the checkout after installation
because the configuration links point into it.

Optional environment variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `NVIM_VERSION` | `latest` | Neovim release tag, e.g. `v0.12.6` |
| `TREE_SITTER_VERSION` | `latest` | Tree-sitter CLI release tag |
| `DOTFILES_DIR` | Script directory | Checkout to link |
| `LOG_FILE` | `~/install.log` | Append installation output |
| `CHANGE_SHELL` | `0` | Set to `1` to make fish the account login shell |

Pinned releases must provide GitHub asset SHA-256 digests. Downloads require
access to GitHub and its release API. Ghostty starts fish directly. With
`CHANGE_SHELL=1`, the installer registers fish in `/etc/shells` if needed and
runs `chsh`. This can require administrator access and account authentication.

Run offline checks with Python 3, Bash, fish, Git, GNU Stow and jq.

```sh
python3 -m unittest discover -s tests -v
bash -n install.sh
bash -n cleanup.sh
for file in .config/fish/config.fish .config/fish/functions/*.fish; do fish -n "$file"; done
```
