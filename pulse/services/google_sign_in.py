"""Signing in with Google, from the desktop application's side.

The application does not talk to Google. It opens the student's own browser at
the PULSE server, which does the Google part, and listens on a loopback socket
for the server to hand back a one-time code. That code is swapped for ordinary
PULSE tokens.

Doing it this way means the application ships no Google credentials at all. A
package on an app store can be unpacked, and a credential inside every copy is
a credential everybody has.

Why the student's own browser rather than a window inside PULSE: because they
can see the address bar. A password typed into a web view drawn by the
application is a password typed into whatever that application chose to draw,
and there is no way for them to tell the difference. Every OAuth guideline
written in the last decade says the same thing, for that reason.

Blocking, like everything else in services. The interface runs it on a worker.
"""

from __future__ import annotations

import http.server
import secrets
import socket
import threading
import urllib.parse
import webbrowser
from dataclasses import dataclass

from pulse.core.logging_setup import get_logger
from pulse.services.remote import RemoteError

logger = get_logger(__name__)

#: How long to wait for somebody to finish in the browser. Long enough to
#: find a password, short enough that a forgotten window does not hold a
#: socket open all day.
WAIT_SECONDS = 180

#: Where the browser lands when it is done. Plain text, because nobody should
#: be reading it: the application takes over again the moment it arrives.
DONE_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Signed in - PULSE</title>
<style>
 body {{ font: 16px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif;
        background: #F1F3EC; color: #13170F; margin: 0;
        display: grid; place-items: center; min-height: 100vh; padding: 24px }}
 main {{ background: #fff; border-radius: 18px; padding: 32px; max-width: 26rem;
         text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,.08) }}
 h1 {{ margin: 0 0 .5rem; font-size: 1.4rem }}
 p {{ color: #5A6150 }}
</style></head>
<body><main><h1>{heading}</h1><p>{message}</p></main></body></html>"""


@dataclass(frozen=True, slots=True)
class GoogleResult:
    """What came back from the browser."""

    code: str
    needs_profile: bool


class _Catcher(http.server.BaseHTTPRequestHandler):
    """Catches the one request the server redirects the browser to."""

    code: str | None = None
    needs_profile: bool = False
    wanted_path = "/done"

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != self.wanted_path:
            self.send_error(404)
            return
        query = urllib.parse.parse_qs(parsed.query)
        _Catcher.code = (query.get("code") or [None])[0]
        _Catcher.needs_profile = (query.get("needs") or [""])[0] == "profile"

        signed_in = bool(_Catcher.code)
        body = DONE_PAGE.format(
            heading="Signed in" if signed_in else "Sign-in did not finish",
            message=(
                "You can close this tab and go back to PULSE."
                if signed_in
                else "Nothing has changed. Try again from PULSE."
            ),
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        """Quiet. http.server writes to stderr by default."""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def sign_in_with_google(server_url: str, *, open_browser=webbrowser.open) -> GoogleResult:
    """Run the whole browser round trip and return the one-time code.

    Raises :class:`RemoteError` with something a student can act on if the
    browser never comes back.
    """
    _Catcher.code = None
    _Catcher.needs_profile = False

    port = _free_port()
    redirect = f"http://127.0.0.1:{port}/done"
    state = secrets.token_urlsafe(16)
    start = (
        f"{server_url.rstrip('/')}/auth/google/start?"
        + urllib.parse.urlencode({"redirect": redirect, "state": state})
    )

    httpd = http.server.HTTPServer(("127.0.0.1", port), _Catcher)
    httpd.timeout = 1
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2})
    thread.daemon = True
    thread.start()
    try:
        logger.info("Opening the browser for Google sign-in")
        if not open_browser(start):
            raise RemoteError(
                "PULSE could not open your browser. Sign in with an email "
                "address and password instead.",
                code="no_browser",
            )
        waited = 0.0
        while _Catcher.code is None and waited < WAIT_SECONDS:
            thread.join(0.2)
            waited += 0.2
    finally:
        httpd.shutdown()
        httpd.server_close()

    if not _Catcher.code:
        raise RemoteError(
            "The Google sign-in was not finished. Nothing has changed.",
            code="google_timeout",
            retryable=True,
        )
    return GoogleResult(code=_Catcher.code, needs_profile=_Catcher.needs_profile)
