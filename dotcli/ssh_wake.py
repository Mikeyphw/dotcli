"""Private, supervised HTTP wake request; never follows redirects or proxies."""

from __future__ import annotations

import http.client
import sys
import urllib.error
import urllib.parse
import urllib.request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_wake(url: str) -> bool:
    # This helper is invoked only with a validated configured endpoint.
    try:
        parsed = urllib.parse.urlsplit(url)
        if (
            parsed.scheme != "http"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port is None
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            return False
        req = urllib.request.Request(
            url, data=b"wake-ssh", method="POST", headers={"Content-Type": "text/plain"}
        )
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _NoRedirect()
        )
        with opener.open(req, timeout=8) as response:
            return 200 <= response.status < 300
    except (ValueError, urllib.error.URLError, http.client.HTTPException, OSError):
        return False


def main() -> int:
    if len(sys.argv) != 2:
        return 2
    return 0 if request_wake(sys.argv[1]) else 1


if __name__ == "__main__":
    sys.exit(main())
