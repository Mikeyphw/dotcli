# Thin repo reference for the active local ~/.zshrc bootstrap.
[[ -o interactive ]] || return 0

: "${DOTCLI:=$HOME/.local/share/dotcli}"
: "${DOTFILES:=$DOTCLI/dotfiles}"
: "${HOSTFOLDER:=pc}"
: "${HOSTNAME:=mike_550XDA}"
: "${REPO:=git@github.com:Mikeyphw/MyDotFiles.git}"

export DOTCLI DOTFILES HOSTFOLDER HOSTNAME REPO

# >>> dotcli zsh >>>
[[ -r "/home/mike/.config/dotcli/generated/zsh/zshrc" ]] && source "/home/mike/.config/dotcli/generated/zsh/zshrc"
# <<< dotcli zsh <<<
