#compdef startubuntu.zsh ./startubuntu.zsh

# zsh completion for start.sh
_startsh() {
  local -a options
  local ubuntupath="/data/local/tmp/chrootubuntu"

  options=(
    '(-l -g -r --login --login-gui --root-login)'{-l,--login}'[Start login shell (zsh) as user mike]'
    '(-l -g -r --login --login-gui --root-login)'{-g,--login-gui}'[Start login shell and trigger GUI setup]'
    '(-l -g -r --login --login-gui --root-login)'{-r,--root-login}'[Start login shell as root]'
    '(-v -g --vnc --login-gui)'{-v,--vnc}'[Enable VNC environment]'
    '(-c --command)'{-c,--command}'[Run custom command and remaining arguments inside chroot]:command:_command_names' '*::command argument:_normal'
    '(-d --debug)'{-d,--debug}'[Enable debug mode (log to console + file)]'
    '(-h --help)'{-h,--help}'[Show usage help]'
  )

  _arguments -s $options

  case $state in
    command)
      local -a cmds
      if sudo test -d "$ubuntupath"; then
        cmds=(
          ${(f)"$(sudo busybox chroot "$ubuntupath" /bin/bash -c 'compgen -c' 2>/dev/null)"}
        )
      fi
      if (( ${#cmds[@]} > 0 )); then
        local sel
        sel=$(printf "%s\n" "${cmds[@]}" | sort -u | fzf --height=40% --reverse --prompt="Chroot command > " --border) || return
        compadd -- $sel
      fi
      ;;
  esac
}

compdef _startsh startubuntu.zsh startubuntu
