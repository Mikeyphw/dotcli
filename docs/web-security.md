# Web security hardening (M14)

DotCLI administers the owner's files and remote hosts. It is not a multi-tenant service. Keep its Web listener private and use an unpredictable owner token when authentication is enabled.

## Transport and Host boundary

The default Web listener permits loopback HTTP with an exact Host name of `localhost`, `127.0.0.1`, or `[::1]`. Unlisted and malformed Host values are rejected before authentication or routing, including DNS-rebinding requests. A non-loopback peer cannot gain local HTTP access by sending a loopback Host header. Extra allowed names or IP addresses are specified using `DOTCLI_WEB_ALLOWED_HOSTS` (comma separated, no ports, wildcards or IPv6 brackets). Allowlist changes require an app restart.

For access from another machine, prefer SSH forwarding to the unchanged localhost listener. For a TLS reverse proxy, configure the following environment in the DotCLI server process (provide the authentication token separately from a private secret source):

```sh
export DOTCLI_WEB_ALLOW_REMOTE=1
export DOTCLI_WEB_ALLOWED_HOSTS=dotcli.example.net
export DOTCLI_WEB_TRUSTED_PROXY_IPS=127.0.0.1
```

The proxy must terminate real HTTPS, preserve the intended HTTP Host and replace incoming forwarding headers with verified values. Bind the upstream listener to loopback or a private authenticated network and prevent clients from reaching it directly. The proxy IP list accepts exact IPs only; forwarding headers are disabled by default. The native `dotcli web` and `dotcli-web` entrypoints configure Uvicorn accordingly, without relying on ambient proxy trust settings. If an external ASGI deployment is used, configure its equivalent trust policy explicitly. Plain HTTP on non-loopback peers/hosts is refused even with a valid token. A reverse proxy is not created by the remote flag; verify its TLS, access controls and request logging independently. Never enable forwarded headers from arbitrary peers. An allowed HTTPS origin receives HSTS; use stable host names for HTTPS deployment.

## Request and response boundaries

- Malformed or duplicate security/framing headers, foreign Origin/Referer, null origins and cross-site Fetch Metadata are refused before routes run. Browser form CSRF checks remain mandatory, including login, cancellation and reconciliation. Nonbrowser API clients without browser-origin headers retain the existing credential and CSRF requirements.
- Non-read requests have a 64 KiB body limit and a 10-second total body-read deadline, including chunked bodies. Form media types are supported; JSON mutation bodies and ambiguous lengths are refused. No WebSocket route is enabled.
- HTML, JSON, static assets, refusals, errors and event streams use no-store, no-referrer, MIME-sniff prevention, frame denial, same-origin resource policy and strict Content Security Policy. Local `/docs` and `/redoc` now display a self-contained API reference and a link to `/openapi.json` instead of running third-party CDN JavaScript. Interactive Swagger/Redoc consoles are intentionally not embedded; the OpenAPI schema remains available.
- Eight failed explicit credential attempts per peer in 60 seconds trigger HTTP 429 with Retry-After. Browser login and header credentials share the limit; successful authentication clears that peer's counter. The bounded process-local table is not a distributed rate limiter; configure appropriate upstream connection/rate limits. Session cookies continue to be revocable and expiring as documented in [Web authentication](web-authentication.md).
- Flash results are bounded to 128 process-local entries for ten minutes; new entries evict the oldest. Access logs are disabled by the supported launchers to avoid exposing query strings. Web errors and operation streams share known-credential and labelled-secret redaction, including common encoded Basic credentials and quoted multiline values. Unexpected response bodies are generic. Do not place credentials in URLs or raw commands; arbitrary unlabeled output and historical server/proxy logs cannot be guaranteed secret-free.

M14 does not provide a production TLS certificate, external firewall, distributed brute-force protection, multi-user authorization, or security acceptance for prior milestones. Verify deployment independently and keep the remote flag off when it is not needed.
