# Setup fzf
# ---------
if [[ ! "$PATH" == */home/mike/.fzf/bin* ]]; then
  PATH="${PATH:+${PATH}:}/home/mike/.fzf/bin"
fi

if [[ -o interactive && -t 0 && -z "${ZSH_EXECUTION_STRING:-}" ]]; then
  source <(fzf --zsh)
fi
