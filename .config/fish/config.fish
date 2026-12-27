set -gx EDITOR nvim
set -gx VISUAL nvim

# A login shell on macOS can inherit a minimal or reordered PATH.
if status is-login; or not set -q HOMEBREW_PREFIX
    for brew in /opt/homebrew/bin/brew /usr/local/bin/brew
        if test -x $brew
            $brew shellenv fish | source
            break
        end
    end
end

# Prefer Homebrew over an inherited standalone fzf on Macs.
if set -q HOMEBREW_PREFIX; and test -x "$HOMEBREW_PREFIX/bin/fzf"
    fish_add_path --path --append --move "$HOME/.fzf/bin"
else
    fish_add_path --path --move "$HOME/.fzf/bin"
end
fish_add_path --path --move "$HOME/.local/bin" /opt/iverilog-12/bin
fish_add_path --path --append /opt/nvim-linux-x86_64/bin \
    "$HOME/riscv/riscv-gnu-toolchain" /opt/riscv/bin "$HOME/perl5/bin"

if test -d "$HOME/perl5"
    set -gx --path PERL5LIB $PERL5LIB
    set -gx --path PERL_LOCAL_LIB_ROOT $PERL_LOCAL_LIB_ROOT
    contains -- "$HOME/perl5/lib/perl5" $PERL5LIB; or set -p PERL5LIB "$HOME/perl5/lib/perl5"
    contains -- "$HOME/perl5" $PERL_LOCAL_LIB_ROOT; or set -p PERL_LOCAL_LIB_ROOT "$HOME/perl5"
    set -gx PERL_MB_OPT "--install_base \"$HOME/perl5\""
    set -gx PERL_MM_OPT "INSTALL_BASE=\"$HOME/perl5\""
end

set -l cuda "$CUDA_HOME"
test -n "$cuda"; or set cuda /usr/local/cuda
if test -d "$cuda"
    set -gx CUDA_HOME "$cuda"
    fish_add_path --path --append "$cuda/bin"
    contains -- "$cuda/lib64" $LD_LIBRARY_PATH; or set -gxp LD_LIBRARY_PATH "$cuda/lib64"
end

status is-interactive; or return

# tmux starts the shell named here even when the account login shell differs.
set -gx SHELL (command -s fish)
set -g fish_greeting
set -gx LSCOLORS Gxfxcxdxbxegedabagacad
set -q PAGER; or set -gx PAGER less
set -q LESS; or set -gx LESS -R
set -gx LESS_TERMCAP_md (set_color --bold red)
set -gx LESS_TERMCAP_us (set_color --bold green)
set -gx LESS_TERMCAP_so (set_color --bold yellow --background blue)
set -gx LESS_TERMCAP_me (set_color normal)
set -gx LESS_TERMCAP_ue $LESS_TERMCAP_me
set -gx LESS_TERMCAP_se $LESS_TERMCAP_me

# Keep history search current across tabs without affecting private shells.
function __dotfiles_merge_history --on-event fish_prompt
    if not set -q fish_private_mode
        builtin history merge
    end
end

if not set -q FZF_DEFAULT_COMMAND; and type -q rg
    set -gx FZF_DEFAULT_COMMAND 'rg --files --hidden --glob "!.git/*"'
end
if type -q zoxide
    zoxide init fish | source
end

alias r 'sh ./run.sh'
alias l 'ls -lah'
alias lsa 'ls -lah'
alias ll 'ls -lh'
alias la 'ls -lAh'
alias md 'mkdir -p'
alias rd rmdir
alias ... 'cd ../..'
alias .... 'cd ../../..'
alias ..... 'cd ../../../..'
alias ...... 'cd ../../../../..'

alias g git
alias ga 'git add'
alias gaa 'git add --all'
alias gapa 'git add --patch'
alias gb 'git branch'
alias gba 'git branch --all'
alias gbd 'git branch --delete'
alias gc 'git commit --verbose'
alias gca 'git commit --verbose --all'
alias gcam 'git commit --all --message'
alias gcmsg 'git commit --message'
alias gco 'git checkout'
alias gcb 'git checkout -b'
alias gcl 'git clone --recurse-submodules'
alias gcp 'git cherry-pick'
alias gd 'git diff'
alias gdca 'git diff --cached'
alias gds 'git diff --staged'
alias gf 'git fetch'
alias gfa 'git fetch --all --tags --prune'
alias gfo 'git fetch origin'
alias gl 'git pull'
alias glo 'git log --oneline --decorate'
alias glog 'git log --oneline --decorate --graph'
alias gloga 'git log --oneline --decorate --graph --all'
alias gm 'git merge'
alias gp 'git push'
alias gpr 'git pull --rebase'
alias gpra 'git pull --rebase --autostash'
alias grb 'git rebase'
alias grba 'git rebase --abort'
alias grbc 'git rebase --continue'
alias grbi 'git rebase --interactive'
alias grbs 'git rebase --skip'
alias grf 'git reflog'
alias grs 'git restore'
alias grst 'git restore --staged'
alias grv 'git remote --verbose'
alias gsh 'git show'
alias gst 'git status'
alias gss 'git status --short'
alias gsb 'git status --short --branch'
alias gsta 'git stash push'
alias gstaa 'git stash apply'
alias gstd 'git stash drop'
alias gstl 'git stash list'
alias gstp 'git stash pop'
alias gsw 'git switch'
alias gswc 'git switch --create'
