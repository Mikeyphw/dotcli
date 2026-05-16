# Host-specific shell state preserved from the previous Termux ~/.zshrc.

export REPO="${REPO:-https://github.com/Mikeyphw/MyDotFiles.git}"
export OMP_THEME="${OMP_THEME:-multiverse-neon.omp.json}"

if [[ -f "$HOME/.config/broot/launcher/bash/br" ]]; then
  source "$HOME/.config/broot/launcher/bash/br"
fi

if [[ -f "$HOME/.asdf/asdf.sh" ]]; then
  source "$HOME/.asdf/asdf.sh"
fi

if command -v direnv >/dev/null 2>&1; then
  smart_eval direnv hook zsh
fi

if [[ -d "$HOME/.zsh-plugins/safe-rm-zsh" ]]; then
  fpath_prepend "$HOME/.zsh-plugins/safe-rm-zsh"
  alias rms="$HOME/.zsh-plugins/safe-rm-zsh/safe-rm.zsh"
fi

if [[ -z "${NOART:-}" && -z "${FASTFETCH_RUN:-}" ]] && ! command -v fastfetch >/dev/null 2>&1 && [[ -x "$DOTFILES/termux/bin/alien.sh" ]]; then
  "$DOTFILES/termux/bin/alien.sh"
fi
