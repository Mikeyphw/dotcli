#!/bin/bash

# Prepend PATH
export PATH="$HOME/.local/bin/common:$HOME/.local/bin/specific:$PATH"

# Add completions to fpath
fpath=($HOME/.completions/common $HOME/.completions/specific $fpath)

# Source files
source "$DOTFILES/common/sourcing/rust-utils.zsh"
source "$DOTFILES/common/sourcing/aliases.sh"
source "$DOTFILES/common/sourcing/functions.sh"
source "$DOTFILES/common/sourcing/fzf.zsh"
source "$DOTFILES/common/sourcing/exports.sh"
source "$DOTFILES/common/sourcing/config.sh"
source "$DOTFILES/common/sourcing/zoxide.zsh"
