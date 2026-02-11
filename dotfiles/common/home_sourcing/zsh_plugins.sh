# ~/.zsh/zinit-plugins.zsh
# Assumes zinit is already installed & sourced before this file.

# ┌────────────────────────────────────────────┐
# │               Host-specific                │
# └────────────────────────────────────────────┘
if [[ "${HOSTNAME:-}" == "mike_550XDA" ]]; then
  zinit wait"1" lucid light-mode for \
    amyreese/zsh-titles
fi

# ┌────────────────────────────────────────────┐
# │                 Core UX                    │
# └────────────────────────────────────────────┘
zinit wait"1" lucid for \
  chrissicool/zsh-256color \
  none9632/zsh-sudo \
  mellbourn/zabb

# ┌────────────────────────────────────────────┐
# │                   FZF                      │
# └────────────────────────────────────────────┘
fzf_plugins=(
  Aloxaf/fzf-tab
  # mrjohannchang/fz.sh
  # ppcamp/zsh-fzf-rg
)
zinit wait"1" lucid light-mode for "${fzf_plugins[@]}"
unset fzf_plugins

# ┌────────────────────────────────────────────┐
# │       Navigation & Productivity Tools      │
# └────────────────────────────────────────────┘
zinit light qoomon/zsh-lazyload

zinit wait"1" lucid light-mode for \
  fdw/yazi-zoxide-zsh \
  kjhaber/tm.zsh \
  RobertAudi/tsm \
  z-shell/zsh-lsd \
  QuarticCat/zsh-smartcache \
  romkatv/zsh-no-ps2 \
  Freed-Wu/zsh-command-not-found \
  Automaat/zsh-clean-history \
  tolkonepiu/vscode-shell-integration-zsh-plugin \
  lgdevlop/zsh-smart-insert 
  #MichaelAquilina/zsh-autoswitch-virtualenv

# Atuin: keep ONE (official)
zinit wait"1" lucid light-mode for \
  atuinsh/atuin

# ┌────────────────────────────────────────────┐
# │         Oh My Zsh Plugins & Libs           │
# └────────────────────────────────────────────┘
OMZ_REPO="ohmyzsh/ohmyzsh"

zinit ice wait"1" lucid pick"lib/*.zsh"
zinit light "${OMZ_REPO}"

omz_plugins=(
  colored-man-pages
  copybuffer
  copyfile
  copypath
  extract
  magic-enter
  fancy-ctrl-z
  otp
)

for p in "${omz_plugins[@]}"; do
  zinit ice wait"1" lucid pick"plugins/${p}/${p}.plugin.zsh"
  zinit light "${OMZ_REPO}"
done

unset OMZ_REPO omz_plugins p

# ┌────────────────────────────────────────────┐
# │           Prompt & Visual Enhancements     │
# └────────────────────────────────────────────┘
zinit wait"1" lucid light-mode for \
  zpm-zsh/colors \
  zpm-zsh/colorize \
  marlonrichert/zcolors \
  Freed-Wu/zsh-help
# ┌────────────────────────────────────────────┐
# │           Feedback & Notifications         │
# └────────────────────────────────────────────┘
zinit wait"1" lucid light-mode for \
  brymck/print-alias

# ┌────────────────────────────────────────────┐
# │           Error Handling & UX Helpers      │
# └────────────────────────────────────────────┘
zinit wait"1" lucid light-mode for \
  bepisdev/zshclean \
  akash329d/zsh-alias-finder

# ┌────────────────────────────────────────────┐
# │         Completions & Suggestions          │
# └────────────────────────────────────────────┘
zinit ice wait"0" lucid light-mode blockf \
  atinit='fpath+=("$HOME/.completions/common" "$HOME/.completions/specific")'
zinit light zsh-users/zsh-completions

zinit ice wait"1" lucid nocd depth=1 blockf \
  atinit='ZSH_BASH_COMPLETIONS_FALLBACK_LAZYLOAD_DISABLE=true'
zinit light 3v1n0/zsh-bash-completions-fallback

completion_plugins_extra=(
  MenkeTechnologies/zsh-cargo-completion
  z-shell/zsh-fancy-completions
)
zinit wait"1" lucid light-mode blockf for "${completion_plugins_extra[@]}"
unset completion_plugins_extra

zinit wait"2" lucid light-mode for \
  murku/omz_poetry_plugin \
  zsh-users/zsh-autosuggestions \
  zsh-users/zsh-history-substring-search 

# Load highlighting last
zinit wait"2" lucid light-mode for \
  zdharma-continuum/fast-syntax-highlighting

# Replay compdefs/hooks for deferred completion plugins
#zinit cdreplay -q

# ┌────────────────────────────────────────────┐
# │                 Optional                  │
# └────────────────────────────────────────────┘
# zinit wait"1" lucid light-mode for mattmc3/zsh-safe-rm
# zinit wait"1" lucid light-mode for hlissner/zsh-autopair
# zinit wait"1" lucid light-mode for jnooree/zoxide-zsh-completion
# zinit wait"1" lucid light-mode for wintermi/zsh-oh-my-posh
