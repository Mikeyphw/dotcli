# Yazi config

This config keeps only your current flavor/theme and builds a new setup around the requested plugins, with overlapping plugins removed and key prefixes cleaned up.

## Included config files

- `theme.toml`
- `flavors/`
- `yazi.toml`
- `init.lua`
- `keymap.toml`
- `install-plugins.sh`
- `install-yazi-prompt.sh`

## Notes

- `file-extra-metadata.yazi` is wired as a fallback previewer and spotter.
- `video-grid.yazi` is enabled with a reduced `macro_workers` value to avoid too many parallel `ffmpeg` processes.

## External dependencies

Depending on which plugins you use, you may need tools such as:

- `fzf`
- `ripgrep`
- `bat`
- `rich-cli`
- `ffmpeg` / `ffprobe`
- `mediainfo`
- `libreoffice`
- `pdftoppm`
- `swayimg`
- `rsync`
- `nushell`
- `kdeconnect-cli`
- `inotifywait` / `inotify-tools`

## Install

Run:

```bash
cd ~/.config/yazi
bash install-plugins.sh
bash install-yazi-prompt.sh zsh    # or: bash / zsh-p10k / fish-tide
```
