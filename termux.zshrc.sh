# ~/.zshrc (Termux bootstrap)

[[ -o interactive ]] || return 0

: "${DOTCLI:=$HOME/.local/share/dotcli}"
: "${DOTFILES:=$DOTCLI/dotfiles}"
: "${HOSTFOLDER:=termux}"
: "${HOSTNAME:=termux}"
: "${REPO:=https://github.com/Mikeyphw/MyDotFiles.git}"

export DOTCLI DOTFILES HOSTFOLDER HOSTNAME REPO

