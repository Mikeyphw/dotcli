zinit ice wait"1" lucid light-mode
zinit light lincheney/fzf-tab-completion

zinit ice wait"1" lucid light-mode
zinit light ppcamp/zsh-fzf-rg

#zinit ice wait"1" lucid light-mode
#zinit light z-shell/zsh-fancy-completions

zinit ice wait"1" lucid light-mode
zinit light MenkeTechnologies/zsh-cargo-completion

#zinit wait lucid nocd depth=1 \
#  atinit='ZSH_BASH_COMPLETIONS_FALLBACK_LAZYLOAD_DISABLE=true' \
#    for 3v1n0/zsh-bash-completions-fallback

zinit ice wait"1" lucid light-mode
zinit light marcelohmdias/zsh-atuin

#zinit ice wait"1" lucid light-mode
zinit light QuarticCat/zsh-smartcache

zinit ice wait"1" lucid light-mode
zinit light jnooree/zoxide-zsh-completion

# ┌────────────────────────────────────────────┐
# │         Oh My Zsh Plugins & Libs           │
# └────────────────────────────────────────────┘

zinit ice pick"lib/*.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/colored-man-pages/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/copybuffer/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/copyfile/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/copypath/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/extract/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/magic-enter/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/fancy-ctrl-z/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

zinit ice pick"plugins/otp/*.plugin.zsh"
zinit light ohmyzsh/ohmyzsh

# ┌────────────────────────────────────────────┐
# │         Navigation & Productivity Tools    │
# └────────────────────────────────────────────┘

zinit ice wait"1" lucid light-mode
zinit light babarot/enhancd

zinit ice wait"1" lucid light-mode
zinit light fdw/yazi-zoxide-zsh

zinit ice wait"1" lucid light-mode
zinit light qoomon/zsh-lazyload

zinit ice wait"1" lucid light-mode
zinit light aubreypwd/zsh-plugin-require

zinit ice wait"1" lucid light-mode
zinit light kjhaber/tm.zsh

zinit ice wait"1" lucid light-mode
zinit light RobertAudi/tsm

zinit ice wait"1" lucid light-mode
zinit light z-shell/zsh-lsd

zinit ice wait"1" lucid light-mode
zinit light atuinsh/atuin

zinit ice wait"1" lucid light-mode
zinit light amyreese/zsh-titles

# ┌────────────────────────────────────────────┐
# │           Prompt & Visual Enhancements     │
# └────────────────────────────────────────────┘
zinit ice wait"1" lucid light-mode
zinit light zpm-zsh/colors

zinit ice wait"1" lucid light-mode
zinit light zpm-zsh/colorize

zinit ice wait"1" lucid light-mode
zinit light marlonrichert/zcolors

#zinit ice wait"1" lucid light-mode
#zinit light wintermi/zsh-oh-my-posh

# ┌────────────────────────────────────────────┐
# │           Feedback & Notifications         │
# └────────────────────────────────────────────┘
zinit ice wait"1" lucid light-mode
zinit light MichaelAquilina/zsh-auto-notify

zinit ice wait"1" lucid light-mode
zinit light brymck/print-alias

zinit ice wait"1" lucid light-mode
zinit light molovo/revolver

# ┌────────────────────────────────────────────┐
# │           Error Handling & UX Helpers      │
# └────────────────────────────────────────────┘
zinit ice wait"1" lucid light-mode
zinit light laggardkernel/zsh-thefuck

zinit ice wait"1" lucid light-mode
zinit light bepisdev/zshclean

zinit ice wait"1" lucid light-mode
zinit light ahmubashshir/zinsults

zinit ice wait"1" lucid light-mode
zinit light akash329d/zsh-alias-finder

# ┌────────────────────────────────────────────┐
# │         Completion & Suggestions           │
# └────────────────────────────────────────────┘
zinit ice wait"0" lucid atinit='fpath+=("$HOME/.completions/common" "$HOME/.completions/specific")'
zinit ice wait"2" blockf pick"src" lucid light-mode
zinit light zsh-users/zsh-completions

zinit ice wait"2" lucid light-mode
zinit light zsh-users/zsh-autosuggestions

# ┌────────────────────────────────────────────┐
# │         Final Deferred Visual Plugins      │
# └────────────────────────────────────────────┘

# Load history substring search first
zinit ice wait"2" lucid light-mode
zinit light zsh-users/zsh-history-substring-search

# Load syntax highlighting after
zinit ice wait"2" lucid light-mode
zinit light zdharma-continuum/fast-syntax-highlighting
