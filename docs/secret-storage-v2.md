# Managed secret storage v2

New and updated managed environment secrets use AES-256-GCM, random 16-byte salt and 12-byte nonce, and a fixed Scrypt cost (N=32768, r=8, p=3). The version and header are authenticated. The historical registry filename is retained. Legacy OpenSSL AES-CBC registries can be read but cannot be authenticated; verification explicitly distinguishes readable legacy input from authenticated v2.

- `dotcli env secrets status`: identify the registry format without decrypting.
- `dotcli env secrets verify`: verify the registry using `DOTCLI_SECRET_KEY` or a hidden interactive prompt.
- `dotcli env secrets migrate --yes`: atomically rewrite a readable legacy registry to v2; repeat invocation is a no-op.
- `dotcli env secrets rotate --yes`: use the old passphrase and a distinct confirmed new passphrase (or `DOTCLI_NEW_SECRET_KEY` in a noninteractive process). Update your external key source after success; DotCLI does not change it or publish the registry remotely.
- `dotcli env secrets contain --yes`: explicitly convert existing managed plaintext credential-like entries, all or none. This does not erase historical Git objects, backups, unmanaged scripts or other external copies.

New credentials must use encrypted references; CLI editing uses hidden input rather than raw environment-manifest editing. Runtime shell exports remain plaintext by necessity, with private files and generated directories and Zsh trace suppression during assignments. Remote arbitrary-command output is withheld in Web logs; other captured output is sanitized before publication. Do not use shell tracing after loading credentials if a command might expand them.

`dotcli execution receipt ID` exposes shared operation metadata and outcome; `dotcli execution cancel ID` requests cooperative cancellation by exact reservation ID. Neither proves that external changes were reverted. The Web operation page uses the same receipt and cancellation backend.
