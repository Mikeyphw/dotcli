# dotcli zsh/zinit

The plugin manifest lives in `dotfiles/bin/zsh_plugins.yaml`.
The file mapping and source-order manifest lives in `dotfiles/bin/dotclirc.yaml`.

The generated zsh hook now sources `~/.config/dotcli/generated/zsh/current.zsh`.
That dispatcher resolves the active shell context and then sources a context file such as:

- `user.zsh`
- `termux-root.zsh`
- `sudo.zsh`
- `root-login.zsh`
- `chroot-debian.zsh`
- `chroot-root-debian.zsh`

The oh-my-posh prompt init resolves themes from `OMP_THEMES_DIR/$OMP_THEME`.
On this checkout the default theme directory is `~/.config/oh-my-posh/themes`, and
prompt init is skipped cleanly when the resolved theme file is missing.

`zsh_plugins.yaml` is group-oriented:

- top-level `mode: groups|individual`
- top-level `default_group`
- `groups.<name>.order` and optional `groups.<name>.phase`
- `groups.<name>.plugins[].order`
- `groups.<name>.plugins[].zinit` for first-class zinit flags such as `lucid`, `wait`, `blockf`, `atinit`, `atload`, `from`, and `depth`
- `groups.<name>.contexts` / `exclude_contexts`
- `groups.<name>.plugins[].contexts` / `exclude_contexts`

`dotclirc.yaml` entries support the same host/context selectors:

- `only_hosts`
- `exclude_hosts`
- `contexts`
- `exclude_contexts`

Useful inspection commands:

- `dotcli zsh plugins`
- `dotcli zsh groups`
- `dotcli zsh startup plan`
- `dotcli zsh startup doctor`
- `dotcli zsh startup plan -H termux -C chroot:debian`
- `dotcli zsh completion doctor -H termux -C termux-root`
- `dotcli zsh zinit blocks`

Use a small managed block in `~/.zshrc`:

```zsh
# >>> dotcli zsh >>>
[[ -r "$HOME/.config/dotcli/generated/zsh/current.zsh" ]] && source "$HOME/.config/dotcli/generated/zsh/current.zsh"
# <<< dotcli zsh <<<
```

Treat full host zshrc files as legacy references. New shell behavior should go into repo-managed sourcing fragments plus the YAML manifests above.
