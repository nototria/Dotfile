export ZSH="$HOME/.oh-my-zsh"
export EDITOR="nvim"
export VISUAL="nvim"

if [[ -z "${HOMEBREW_PREFIX:-}" ]]; then
  if [[ -x /opt/homebrew/bin/brew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
  elif [[ -x /usr/local/bin/brew ]]; then
    eval "$(/usr/local/bin/brew shellenv)"
  fi
fi

typeset -U path PATH
path=("$HOME/.local/bin" "$HOME/.fzf/bin" $path)
for bin_dir in \
  /opt/nvim-linux-x86_64/bin \
  "$HOME/riscv/riscv-gnu-toolchain" \
  "$HOME/perl5/bin"; do
  [[ ! -d "$bin_dir" ]] || path+=("$bin_dir")
done
unset bin_dir

if [[ -d "$HOME/perl5" ]]; then
  export PERL5LIB="$HOME/perl5/lib/perl5${PERL5LIB:+:$PERL5LIB}"
  export PERL_LOCAL_LIB_ROOT="$HOME/perl5${PERL_LOCAL_LIB_ROOT:+:$PERL_LOCAL_LIB_ROOT}"
  export PERL_MB_OPT="--install_base \"$HOME/perl5\""
  export PERL_MM_OPT="INSTALL_BASE=\"$HOME/perl5\""
fi

if [[ -d "${CUDA_HOME:-/usr/local/cuda}" ]]; then
  export CUDA_HOME="${CUDA_HOME:-/usr/local/cuda}"
  path+=("$CUDA_HOME/bin")
  export LD_LIBRARY_PATH="$CUDA_HOME/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi

ZSH_THEME="robbyrussell"
zstyle ':omz:update' mode reminder
zstyle ':omz:update' frequency 13

plugins=(
  git
  fzf
  history-substring-search
  colored-man-pages
  zsh-autosuggestions
  zsh-syntax-highlighting
)

alias r="sh ./run.sh"
source "$ZSH/oh-my-zsh.sh"
[[ ! -f "$HOME/.fzf.zsh" ]] || source "$HOME/.fzf.zsh"
