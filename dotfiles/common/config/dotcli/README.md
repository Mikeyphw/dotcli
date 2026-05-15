# dotcli zsh/zinit

The plugin manifest lives in `dotfiles/bin/zsh_plugins.yaml`.
The file mapping and source-order manifest lives in `dotfiles/bin/dotclirc.yaml`.

Use a small managed block in `~/.zshrc`:

```zsh
# >>> dotcli zsh >>>
[[ -r "$HOME/.config/dotcli/generated/zsh/zshrc" ]] && source "$HOME/.config/dotcli/generated/zsh/zshrc"
# <<< dotcli zsh <<<
```

Treat full host zshrc files as legacy references. New shell behavior should go into repo-managed sourcing fragments plus the YAML manifests above.
