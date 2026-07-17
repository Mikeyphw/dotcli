# Host-specific shell state preserved from the previous Termux ~/.zshrc.

export REPO="${REPO:-https://github.com/Mikeyphw/MyDotFiles.git}"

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

# Keep dotnet restore working on Termux by forcing an ASCII-only /etc/os-release
# through proot. This avoids the NuGet user-agent header failure on this host.
if command -v proot >/dev/null 2>&1 && command -v dotnet >/dev/null 2>&1; then
  typeset -g DOTNET_REAL_BIN="${DOTNET_REAL_BIN:-$(command -v dotnet)}"

  dotnet() {
    local tmpdir
    tmpdir="$(mktemp -d)"
    mkdir -p "$tmpdir/etc"
    printf 'NAME=Termux
PRETTY_NAME=Termux
ID=termux
VERSION_ID=1
' > "$tmpdir/etc/os-release"

    proot -b "$tmpdir/etc:/etc" "$DOTNET_REAL_BIN" "$@"
    local rc=$?
    /data/data/com.termux/files/usr/bin/rm -rf "$tmpdir"
    return $rc
  }
fi

