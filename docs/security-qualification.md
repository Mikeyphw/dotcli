# Security qualification (M15)

This is a single-owner administration tool, not a multi-user service. Run the cumulative local security suite with:

```sh
python -m pytest -q tests/test_m10_m12_execution_secrets.py tests/test_m13_web_authentication.py tests/test_m14_web_security.py tests/test_m15_security_qualification.py tests/test_ov15_16_service_secret_contracts.py tests/test_web_security_and_warnings.py
```

| Boundary | Regression evidence |
| --- | --- |
| Plaintext containment and private generated files | M10–M12, M15; verify encrypted migration, permissions, redacted previews and metadata |
| Authenticated storage | M10–M12; randomized envelopes, wrong key, tampering, legacy migration, rotation, failed write rollback, unsafe links |
| Browser sessions and explicit token authentication | M13, M15; authentication across read and mutation routes, logout, expiration, rotation, restart, session-bound CSRF and stream revocation |
| HTTP and browser isolation | M14, M15; actual route refusal, Host and origin checks, trusted proxy configuration, request framing, size, time and rate limits, response headers; real TCP loopback request control |
| Output containment | M10–M12, M14, M15; suppress arbitrary remote-command output and redact labelled multiline and escaped structured credential values |

M15 also removes legacy sensitive-entry descriptions and tags from displayed metadata and clears them during explicit containment, because these fields may have been inferred from the original plaintext. Re-enter safe descriptions or tags after conversion if needed. Historical copies and arbitrary unlabeled output remain outside the guarantee. The loopback transport test does not establish actual external TLS or proxy deployment security. The test suite does not imply device acceptance, hosted CI, complete supply-chain security, or final package qualification. The independent CI24 roster must contain these regressions; run exact-candidate package qualification and hosted acceptance separately. See [secret storage](secret-storage-v2.md), [Web authentication](web-authentication.md), and [Web security](web-security.md).
