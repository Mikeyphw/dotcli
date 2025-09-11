#!/usr/bin/env bash
#cursor bar or bold pipe
echo -e "\e[2 q"

export COLUMNS LINES

#cursor underline    
echo -e "\e[4 q"

#cursor pipe
echo -e "\e[6 q"

#c

#if [ "$TMUX" == "" ]; then

#  tmux

#fi

#if [ ! -f ~/.scripts/pid/login ]; then
        
  # bash ~/.scripts/login.sh

#fi

#rxfetch

$TERMUX__HOME/.local/bin/alien.sh
( $TERMUX__HOME/chroot-mounts.sh -m -q &> /dev/null & )
# SSH for Git & GitHub!
#SSH_ENV="${HOME}/.ssh/agent-environment"

#function start_agent {
#  termux-toast -b "#FFFFFF" -c "#000000" -g top "Initialising new SSH Agent" &> /dev/null
#  ssh-agent | sed 's/^echo/#echo/' > "${SSH_ENV}"

#  termux-toast -b "#FFFFFF" -c "#000000" -g top "Succeeded" &> /dev/null
#  chmod 600 "${SSH_ENV}"
#  . "${SSH_ENV}" > /dev/null
#  ssh-add;
#}

#if [ -f "${SSH_ENV}" ]; then
#  . "${SSH_ENV}" > /dev/null
#  ps -ef | grep ${SSH_AGENT_PID} | grep ssh-agent$ > /dev/null || {
#    start_agent;
#  }
#else
#  start_agent
#fi
#su -c "chown u0_a579:u0_a579 $PREFIX/tmp"
sudo pkill termux-x11
cd_tmp_dir() {
  local tmp_dir_file="/sdcard/.tmp-dir.txt"
  local tmp_cmd_file="/sdcard/.tmp-cmd.txt"

  if [[ -f "$tmp_dir_file" ]]; then
    local target_dir
    target_dir=$(<"$tmp_dir_file")

    if [[ -d "$target_dir" ]]; then
      cd "$target_dir" || return
      rm "$tmp_dir_file"

      if [[ -f "$tmp_cmd_file" ]]; then
        local cmd
        cmd=$(<"$tmp_cmd_file")
        eval "$cmd"
        rm "$tmp_cmd_file"
      fi
    else
      echo "Target directory '$target_dir' does not exist."
    fi
  fi
}
cd_tmp_dir
