neofetch
#sudo chown root -R /tmp/

if [ -f $HOME/.run_gui ]; then
  sudo rm $HOME/.run_gui
  [ -x "$HOME/.local/bin/gui.sh" ] && "$HOME/.local/bin/gui.sh"
fi

if [ -f $HOME/.run_gui ]; then
  sudo rm $HOME/.run_vnc
  $HOME/.local/bin/vnc.sh
fi

