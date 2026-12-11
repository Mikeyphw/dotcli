# Web authentication (M13)

DotCLI is a single-owner local administration tool, not a multi-user authorization service. The supported `dotcli web` and `dotcli-web` entrypoints bind to loopback by default. Without a token, the default local UI remains usable. Set `DOTCLI_WEB_AUTH_TOKEN` to enable authentication even on loopback; a non-loopback binding also requires `DOTCLI_WEB_ALLOW_REMOTE=1`, a configured token and an exact `DOTCLI_WEB_ALLOWED_HOSTS` allowlist. Do not run an unconfigured ASGI app on a public interface.

Use a high-entropy randomly generated token from a private secret source, not a memorable password or a token in a command argument or URL. Remote cleartext HTTP requests are refused; use a loopback SSH tunnel or a trusted TLS reverse proxy. See [Web security hardening](web-security.md) for exact transport configuration. The remote binding flag does not establish transport encryption. Do not share the token with other users: authenticated clients have the owner's administrative privileges.

## Browser sessions

Open `/auth/login` directly and submit the configured token. Successful sign-in creates an opaque, random, HttpOnly, SameSite=Strict session cookie, with the Secure flag on HTTPS. The server retains only a hash of the opaque session identifier and transient session metadata in memory. Sessions expire eight hours after sign-in; at most 128 are retained in one app process, evicting the oldest when full. Restarting the server or changing the configured credential revokes existing sessions. Removing the credential after authentication has been required fails closed until it is configured again or a deliberately local anonymous server is restarted.

Sign out using the button in the browser. Logout is a CSRF-protected POST, revokes the server-side session, clears the cookie and rotates the CSRF token. Both sign-in and sign-out require a matching CSRF form token and cookie. Authenticated session mutations also validate the CSRF token against server-side session state. All routes except sign-in are protected when authentication is required, including static resources, API documentation, receipts, jobs, event streams and error routes. Authenticated responses are not cacheable. Streams check authorization before each outgoing event; idle streams may remain connected until another event or the client disconnects, but they cannot deliver another event after revocation is observed.

## Existing API clients

`Authorization: Bearer TOKEN`, HTTP Basic with username `dotcli` and the token as password, and `X-Dotcli-Web-Token: TOKEN` remain supported. Explicit invalid Authorization headers are not silently replaced by a session cookie. These credentials authenticate each request independently, so browser session logout does not invalidate an independently supplied valid header. Rotate the configured token and clear the client's stored credentials to revoke such access. All existing form mutation protections remain applicable to header-authenticated clients.

Sessions are not shared between workers or processes. Use the normal single-process server; restarting it requires a fresh sign-in. Existing in-flight administrative operations are not cancelled by sign-out. M14 adds request-origin and transport protections; broader integrated security qualification remains M15 work.
