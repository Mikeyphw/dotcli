# ~/.zshrc

[[ -o interactive ]] || return 0

: "${DOTCLI:=$HOME/.local/share/dotcli}"
: "${DOTFILES:=$DOTCLI/dotfiles}"
: "${HOSTFOLDER:=pc}"
: "${HOSTNAME:=mike_550XDA}"
: "${REPO:=git@github.com:Mikeyphw/MyDotFiles.git}"

export DOTCLI DOTFILES HOSTFOLDER HOSTNAME REPO
# >>> dotcli zsh >>>
[[ -r "/home/mike/.config/dotcli/generated/zsh/current.zsh" ]] && source "/home/mike/.config/dotcli/generated/zsh/current.zsh"
# <<< dotcli zsh <<<
[[ -n "${ZDOTDIR:-}" && -r "$ZDOTDIR/.yazi.sh" ]] && source "$ZDOTDIR/.yazi.sh"
export DOTCLI_SECRET_KEY=3809
#THIS MUST BE AT THE END OF THE FILE FOR SDKMAN TO WORK!!!
export SDKMAN_DIR="$HOME/.sdkman"
[[ -s "$HOME/.sdkman/bin/sdkman-init.sh" ]] && source "$HOME/.sdkman/bin/sdkman-init.sh"
