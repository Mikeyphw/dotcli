# Shared post-completion shell initialization for dotcli-managed zsh.

if (( $+functions[zinit] )); then
  autoload -Uz _zinit
  compdef _zinit zinit
fi

zstyle ':completion:*' menu select
zstyle ':completion:*' matcher-list 'm:{a-zA-Z}={A-Za-z}'
zstyle ':completion:*' completer _expand _complete _correct _approximate
zstyle ':completion:*' use-cache on
zstyle ':completion:*' cache-path "${XDG_CACHE_HOME:-$HOME/.cache}/zsh/compcache"

if command -v pyenv >/dev/null 2>&1; then
  export PYENV_ROOT="$HOME/.pyenv"
  [[ -d "$PYENV_ROOT/bin" ]] && path_add "$PYENV_ROOT/bin"
  smart_eval pyenv init -
  smart_eval pyenv virtualenv-init -
fi

if command -v rbenv >/dev/null 2>&1; then
  smart_eval rbenv init - zsh
fi

if command -v mise >/dev/null 2>&1; then
  smart_eval mise activate zsh
fi

if command -v atuin >/dev/null 2>&1; then
  smart_eval atuin init zsh
fi

if command -v oh-my-posh >/dev/null 2>&1; then
  omp_cfg="$OMP_THEMES_DIR/$OMP_THEME"
  if [[ -f "$omp_cfg" ]]; then
    smart_eval oh-my-posh init zsh --config "$omp_cfg"
  else
    smart_eval oh-my-posh init zsh --config "$HOME/.config/oh-my-posh/themes/peru_dracula.omp.json"
  fi
  unset omp_cfg
fi

export FZF_DEFAULT_OPTS="$FZF_DEFAULT_OPTS \
  --color=fg:#F8F8F2,bg:#161925,hl:#BD93F9 \
  --color=fg+:#F8F8F2,bg+:#232634,hl+:#8BE9FD \
  --color=info:#FFB86C,prompt:#FF79C6,spinner:#BD93F9 \
  --color=pointer:#FF5555,marker:#50FA7B,header:#6272A4 \
  --color=border:#44475A,gutter:-1 \
  --height=40% --layout=reverse --border"

alias linuxbrew-python3="/home/linuxbrew/.linuxbrew/bin/python3"
alias linuxbrew-pip3="/home/linuxbrew/.linuxbrew/bin/pip3"

zcomp-doctor() {
  emulate -L zsh
  print -r -- "ZSH_VERSION=$ZSH_VERSION"
  print -r -- "fpath[1..5]=${(j:,:)fpath[1,5]}"
  print -r -- "compinit dump: $ZSH_COMPDUMP"
  command -v compaudit >/dev/null 2>&1 && compaudit | sed -n '1,20p'
  print -r -- "Try: rm -f ${ZSH_CACHE_DIR}/zcompdump-* && exec zsh"
}

if [[ "${TERM_PROGRAM:-}" != "vscode" ]] && command -v fastfetch >/dev/null 2>&1; then
  fastfetch
fi
