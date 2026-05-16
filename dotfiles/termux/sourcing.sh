#!/bin/bash

# Legacy transition-only shim.
# Keep active Termux shell behavior in:
# - dotfiles/bin/dotclirc.yaml
# - dotfiles/bin/zsh_plugins.yaml
# - dotfiles/common/sourcing/*
# - dotfiles/termux/sourcing/*
# - dotfiles/termux/home_sourcing/*

[ -n "${DOTFILES:-}" ] || return 0

[ -f "$DOTFILES/common/sourcing/10-zsh-env.zsh" ] && source "$DOTFILES/common/sourcing/10-zsh-env.zsh"
[ -f "$DOTFILES/common/sourcing/exports.sh" ] && source "$DOTFILES/common/sourcing/exports.sh"
[ -f "$DOTFILES/termux/sourcing/15-termux-shell.zsh" ] && source "$DOTFILES/termux/sourcing/15-termux-shell.zsh"
[ -f "$DOTFILES/common/sourcing/aliases.sh" ] && source "$DOTFILES/common/sourcing/aliases.sh"
[ -f "$DOTFILES/common/sourcing/functions.sh" ] && source "$DOTFILES/common/sourcing/functions.sh"
[ -f "$DOTFILES/common/sourcing/fzf.zsh" ] && source "$DOTFILES/common/sourcing/fzf.zsh"
[ -f "$DOTFILES/common/sourcing/config.sh" ] && source "$DOTFILES/common/sourcing/config.sh"
[ -f "$DOTFILES/common/sourcing/zoxide.zsh" ] && source "$DOTFILES/common/sourcing/zoxide.zsh"
[ -f "$DOTFILES/termux/home_sourcing/exports.sh" ] && source "$DOTFILES/termux/home_sourcing/exports.sh"
[ -f "$DOTFILES/termux/home_sourcing/autostart.sh" ] && source "$DOTFILES/termux/home_sourcing/autostart.sh"
[ -f "$DOTFILES/termux/home_sourcing/aliases.sh" ] && source "$DOTFILES/termux/home_sourcing/aliases.sh"
[ -f "$DOTFILES/common/sourcing/90-tool-init.zsh" ] && source "$DOTFILES/common/sourcing/90-tool-init.zsh"
