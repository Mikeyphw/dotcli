# Dotcli optional fzf integration
if (( $+commands[fzf] )) && [[ -o interactive && -t 0 && -z "${ZSH_EXECUTION_STRING:-}" ]]; then
  source <(fzf --zsh)
fi
