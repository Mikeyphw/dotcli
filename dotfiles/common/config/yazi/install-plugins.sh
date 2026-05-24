#!/usr/bin/env bash
set -euo pipefail

YAZI_DIR="${HOME}/.config/yazi"
PLUGINS_DIR="${YAZI_DIR}/plugins"
mkdir -p "${PLUGINS_DIR}"

add_pkg() {
  ya pkg add "$1"
}

clone_or_update() {
  local repo_url="$1"
  local dir_name="$2"
  if [ -d "${PLUGINS_DIR}/${dir_name}/.git" ]; then
    git -C "${PLUGINS_DIR}/${dir_name}" pull --ff-only
  else
    rm -rf "${PLUGINS_DIR:?}/${dir_name}"
    git clone "${repo_url}" "${PLUGINS_DIR}/${dir_name}"
  fi
}

# GitHub plugins via ya pkg
add_pkg KKV9/command
add_pkg AnirudhG07/custom-shell
add_pkg josephschmitt/auto-layout
add_pkg boydaihungst/file-extra-metadata
add_pkg yazi-rs/plugins:full-border
add_pkg barbanevosa/linemode-plus
add_pkg hankertrix/augment-command
add_pkg AnirudhG07/plugins-yazi:copy-file-contents
add_pkg boydaihungst/save-clipboard-to-file
add_pkg TD-Sky/sudo
add_pkg pakhromov/batch-rename-gui
add_pkg KKV9/compress
add_pkg yazi-rs/plugins:chmod
add_pkg Deepak22903/kdeconnect-send
add_pkg yazi-rs/plugins:mount
add_pkg uhs-robert/recycle-bin
add_pkg GianniBYoung/rsync
add_pkg h-hg/yamb
add_pkg pakhromov/paste-navigate
add_pkg jessefarinacci/smart-arrow
add_pkg boydaihungst/mediainfo
add_pkg macydnah/office
add_pkg alberti42/faster-piper
add_pkg AminurAlam/yazi-plugins:preview-git
add_pkg ryanda/video-grid.yazi
add_pkg peterfication/mux

# Repos better handled manually
# current-size.yazi disabled due to runtime incompatibility on this setup
clone_or_update https://gitee.com/DreamMaoMao/fg.yazi.git fg.yazi
clone_or_update https://gitee.com/DreamMaoMao/epub.yazi.git epub.yazi

# These URLs work on GitHub mirrors

add_pkg orhnk/system-clipboard.yazi || clone_or_update https://github.com/orhnk/system-clipboard.yazi.git system-clipboard.yazi
add_pkg BBOOXX/file-actions.yazi || clone_or_update https://github.com/BBOOXX/file-actions.yazi.git file-actions.yazi
add_pkg tasnimAlam/thumbnail || clone_or_update https://github.com/tasnimAlam/thumbnail.yazi.git thumbnail.yazi

echo "Plugins installed."
