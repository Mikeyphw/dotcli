# Placeholder legacy zshrc for mike_androidos.
# This host is a chroot that runs inside Termux.
# Copy this file into the target environment and adjust it there as needed.

[[ -o interactive ]] || return 0

: "${DOTCLI:=$HOME/.local/share/dotcli}"
: "${DOTFILES:=$DOTCLI/dotfiles}"
: "${HOSTFOLDER:=mike_androidos}"
: "${HOSTNAME:=mike_androidos}"
: "${REPO:=git@github.com:Mikeyphw/MyDotFiles.git}"
: "${DOTCLI_PARENT_HOST:=termux}"

export DOTCLI DOTFILES HOSTFOLDER HOSTNAME REPO DOTCLI_PARENT_HOST

# >>> dotcli zsh >>>
[[ -r "$HOME/.config/dotcli/generated/zsh/current.zsh" ]] && source "$HOME/.config/dotcli/generated/zsh/current.zsh"
# <<< dotcli zsh <<<
