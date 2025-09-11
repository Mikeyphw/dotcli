# ─── General Utilities ────────────────────────────────────────────────
alias ni='sudo nala install'
alias apt-get="sudo apt-get"
alias fuy='sudo nala update && sudo nala upgrade -y && flatpak update -y'
alias fullupdate='sudo nala update && sudo nala upgrade && flatpak update'
alias hi='sudo nala update && sudo nala upgrade -y && flatpak update -y && delCache'
alias ftpki='flatpak install'

# ─── Clipboard ────────────────────────────────────────────────────────
alias cb="flatpak run app.getclipboard.Clipboard"
alias xcpp='xclip -selection clipboard'

# ─── Game Launchers ───────────────────────────────────────────────────
alias sv='SMAPI_MODS_PATH="$STARDEWMODS" /home/mike/Games/gog/stardew-valley/game/StardewModdingAPI'
alias w32='WINEPREFIX=$HOME/.wine32'
alias wineRunnerMan='wineRunnersManager && source $HOME/.zshrc'


alias encode="python3 $MYSCRIPTS/encode.py"
