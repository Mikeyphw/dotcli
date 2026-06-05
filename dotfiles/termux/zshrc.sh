# Thin repo reference for the active Termux ~/.zshrc bootstrap.
[[ -o interactive ]] || return 0

: "${DOTCLI:=$HOME/.local/share/dotcli}"
: "${DOTFILES:=$DOTCLI/dotfiles}"
: "${HOSTFOLDER:=termux}"
: "${HOSTNAME:=termux}"
: "${REPO:=git@github.com:Mikeyphw/MyDotFiles.git}"

export DOTCLI DOTFILES HOSTFOLDER HOSTNAME REPO

# >>> dotcli zsh >>>
[[ -r "/data/data/com.termux/files/home/.config/dotcli/generated/zsh/current.zsh" ]] && source "/data/data/com.termux/files/home/.config/dotcli/generated/zsh/current.zsh"
# <<< dotcli zsh <<<
