"""Serving the phone web client.

Three static files and nothing else. They are listed by name rather than
resolved from the request, so there is no path for a request to traverse: a
URL that is not one of these three is a 404 before the filesystem is touched.

The client itself has no privileges. It signs in with the same endpoints the
desktop application uses and is refused the same way, so serving it widens the
server's surface by exactly one page - which is why it can be switched off
(``PULSE_WEB_APP=off``) on a server meant to answer the desktop and nothing
else.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response

#: The directory holding the client, beside this module.
WEB_DIR = Path(__file__).parent / "web"

#: Served paths, mapped to the file and its type. Nothing outside this map is
#: reachable, and no filename comes from the request.
FILES: dict[str, tuple[str, str]] = {
    "app.css": ("app.css", "text/css; charset=utf-8"),
    "app.js": ("app.js", "text/javascript; charset=utf-8"),
}

#: Strict, and strict is affordable because the client was written for it:
#: every style and script is its own file, so no inline source has to be
#: allowed. ``connect-src 'self'`` keeps the page talking to this server only,
#: and ``form-action 'none'`` means a form cannot post anywhere at all - the
#: client submits through fetch and never navigates.
CSP = (
    "default-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "connect-src 'self'; "
    "img-src 'self' data:; "
    "base-uri 'none'; "
    "form-action 'none'; "
    "frame-ancestors 'none'"
)


def _serve(name: str, media_type: str) -> Response:
    path = WEB_DIR / name
    if not path.is_file():  # pragma: no cover - a broken install, not a request
        return Response(
            status_code=500,
            content=f"{name} is missing from this installation.",
            media_type="text/plain; charset=utf-8",
        )
    return FileResponse(
        path, media_type=media_type, headers={"Content-Security-Policy": CSP}
    )


def install(app: FastAPI) -> None:
    """Add the client's routes to ``app``."""

    @app.get("/app", include_in_schema=False)
    @app.get("/app/", include_in_schema=False)
    def phone_client() -> Response:
        return _serve("index.html", "text/html; charset=utf-8")

    @app.get("/app/{asset}", include_in_schema=False)
    def phone_asset(asset: str) -> Response:
        known = FILES.get(asset)
        if known is None:
            return Response(
                status_code=404,
                content="Not found.",
                media_type="text/plain; charset=utf-8",
            )
        return _serve(*known)
