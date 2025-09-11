#!/bin/zsh

# Source files from .common-env that came from common/sourcing
[[ -f "$HOME/.common-env/aliases.sh" ]] && source "$HOME/.common-env/aliases.sh"
[[ -f "$HOME/.common-env/exports.sh" ]] && source "$HOME/.common-env/exports.sh"
[[ -f "$HOME/.common-env/functions.sh" ]] && source "$HOME/.common-env/functions.sh"

# Source files from $HOME that came from termux/sourcing
[[ -f "$HOME/aliases.sh" ]] && source "$HOME/aliases.sh"
[[ -f "$HOME/autostart.sh" ]] && source "$HOME/autostart.sh"
[[ -f "$HOME/exports.sh" ]] && source "$HOME/exports.sh"
