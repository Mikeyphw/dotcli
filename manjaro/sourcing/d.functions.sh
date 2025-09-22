ya() {
  if [[ "$1" == "pack" ]]; then
    shift
    command ya pkg "$@"
  else
    command ya "$@"
  fi
}

gitcl() {
    if [ ! -d "$HOME/Git" ]; then
        mkdir "$HOME/Git"
    fi
    cd "$HOME/Git" || return
    git clone "$1"
}
