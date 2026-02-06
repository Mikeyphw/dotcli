# ─── General Utilities ────────────────────────────────────────────────
alias svgview='convert "$1" png:- | kitty +kitten icat'
alias ni='sudo nala install'
alias fuy='sudo nala update && sudo nala upgrade -y && flatpak update -y'
alias fullupdate='sudo nala update && sudo nala upgrade && flatpak update'
alias hi='sudo nala update && sudo nala upgrade -y && flatpak update -y && delCache'
alias fki='flatpak install'
alias fk='flatpak'
alias fkr='flatpak run'
alias encoded="python3 ~/.local/bin/common/encode.py ~/dwhelper ~/Videos "480p30" d --live-stats"
alias encodea="python3 ~/.local/bin/common/encode.py ~/dwhelper ~/Videos "480p30" a --live-stats"
#alias sudo="sudo env "PATH=$PATH""
#alias sudo='sudo env PATH=$(echo $PATH | tr ":" "\n" | grep -v "/home/linuxbrew/.linuxbrew" | paste -sd ":" -) '
alias apt='nala'
alias apt-get='nala'

# ─── Clipboard ────────────────────────────────────────────────────────
alias cb="flatpak run app.getclipboard.Clipboard"
alias xcpp='xclip -selection clipboard'

# ─── Game Launchers ───────────────────────────────────────────────────
alias sv='SMAPI_MODS_PATH="$STARDEWMODS" /home/mike/Games/gog/stardew-valley/game/StardewModdingAPI'
alias w32='WINEPREFIX=$HOME/.wine32'
alias wineRunnerMan='wineRunnersManager && source $HOME/.zshrc'


alias pjct_send="rsync -avz --delete -e 'ssh -p 8022' ~/Documents/Projects/Inventory $IP_MOBILE:/sdcard"
alias send_dtf="rsync -avz --delete -e 'ssh -p 8022' ~/.dotfiles $IP_MOBILE:"
alias get_dtf="rsync -avz --delete -e 'ssh -p 8022' $IP_MOBILE:.dotfiles $HOME"
alias win_mount="vdi_mount_tool --vdi /media/mike/HomeII/VirtualBox_VMs/Win10/Win10.vdi --mountpoint /mnt/windows"
alias win_umount="vdi_mount_tool --umount --vdi /media/mike/HomeII/VirtualBox_VMs/Win10/Win10.vdi --mountpoint /mnt/windows"
