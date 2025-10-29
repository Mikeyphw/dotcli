# ─── Package Management ─────────────────────────────────────────────
alias pi='sudo pacman -S'                             # Install package
alias fuy='sudo pacman -Syu && flatpak update -y'     # Full system + flatpak update (auto-confirm)
alias fullupdate='sudo pacman -Syu && flatpak update' # Full update (manual confirm)
alias hi='sudo pacman -Syu && flatpak update -y && delCache' # Update + cleanup
alias ftpki='flatpak install'                         # Flatpak install
alias sudo='sudo env "PATH=$PATH"'                    # Preserve PATH with sudo

# ─── AUR Support (if yay is installed) ──────────────────────────────
command -v yay >/dev/null && alias yni='yay -S'       # AUR install
command -v yay >/dev/null && alias yupdate='yay -Syu' # AUR update

# ─── Clipboard Utilities ────────────────────────────────────────────
alias cb='flatpak run app.getclipboard.Clipboard'     # Clipboard manager
alias xcpp='xclip -selection clipboard'               # Copy to clipboard

# ─── Cache Cleaning & Maintenance ───────────────────────────────────
alias delCache='command -v paccache >/dev/null && sudo paccache -r'       # Clean old package cache
alias delAllCache='command -v paccache >/dev/null && sudo paccache -rk0'  # Clean all cached packages
alias cleanOrphans='sudo pacman -Rns $(pacman -Qdtq)'                     # Remove orphaned packages
alias cleanFlatpak='flatpak uninstall --unused'                          # Remove unused Flatpak apps
alias cleanAll='delCache && cleanOrphans && cleanFlatpak'                # Full cleanup
alias update='yay -Syu'
alias install='yay -S'
alias remove='yay -Rns'
alias search='yay -Ss'
alias info='yay -Si'
alias clean='yay -Sc'
alias purge='yay -Scc'
alias orphans='yay -Qdtq'
alias remove-orphans='yay -Rns $(yay -Qdtq)'

