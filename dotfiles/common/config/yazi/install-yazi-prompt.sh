#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-zsh}"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

git clone https://github.com/Sonico98/yazi-prompt.sh "${TMP_DIR}/yazi-prompt"

case "${MODE}" in
  bash)
    install -m 0755 "${TMP_DIR}/yazi-prompt/posix/yazi.sh" "${HOME}/.yazi.sh"
    grep -qxF 'source ~/.yazi.sh' "${HOME}/.bashrc" || echo 'source ~/.yazi.sh' >> "${HOME}/.bashrc"
    echo 'Open a new shell or run: source ~/.bashrc'
    ;;
  zsh)
    : "${ZDOTDIR:=${HOME}}"
    install -m 0755 "${TMP_DIR}/yazi-prompt/posix/yazi.sh" "${ZDOTDIR}/.yazi.sh"
    grep -qxF 'source "$ZDOTDIR"/.yazi.sh' "${ZDOTDIR}/.zshrc" || echo 'source "$ZDOTDIR"/.yazi.sh' >> "${ZDOTDIR}/.zshrc"
    echo 'Open a new shell or run: source "$ZDOTDIR"/.zshrc'
    ;;
  zsh-p10k)
    : "${ZDOTDIR:=${HOME}}"
    install -m 0755 "${TMP_DIR}/yazi-prompt/zsh/p10k/yazi_p10k.zsh" "${ZDOTDIR}/.yazi_p10k.zsh"
    echo 'Add yazi to POWERLEVEL9K_LEFT_PROMPT_ELEMENTS or POWERLEVEL9K_RIGHT_PROMPT_ELEMENTS in ~/.p10k.zsh'
    ;;
  fish-tide)
    mkdir -p "${HOME}/.config/fish/functions"
    install -m 0644 "${TMP_DIR}/yazi-prompt/fish/tide/_tide_item_yazi.fish" "${HOME}/.config/fish/functions/_tide_item_yazi.fish"
    echo 'Run: set --universal tide_left_prompt_items os yazi context pwd git newline character && tide reload'
    ;;
  *)
    echo "Usage: $0 {bash|zsh|zsh-p10k|fish-tide}" >&2
    exit 1
    ;;
esac

echo "yazi-prompt.sh installed for ${MODE}."
