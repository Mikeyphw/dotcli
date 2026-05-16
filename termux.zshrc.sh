# ~/.zshrc (Termux bootstrap)

[[ -o interactive ]] || return 0

: "${DOTCLI:=$HOME/.local/share/dotcli}"
: "${DOTFILES:=$DOTCLI/dotfiles}"
: "${HOSTFOLDER:=termux}"
: "${HOSTNAME:=termux}"
: "${REPO:=https://github.com/Mikeyphw/MyDotFiles.git}"

export DOTCLI DOTFILES HOSTFOLDER HOSTNAME REPO

# >>> dotcli zsh >>>
[[ -r "$HOME/.config/dotcli/generated/zsh/zshrc" ]] && source "$HOME/.config/dotcli/generated/zsh/zshrc"
# <<< dotcli zsh <<<
