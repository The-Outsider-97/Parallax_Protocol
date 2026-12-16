"""Parallax-specific server wiring over SLAI's shared loopback HTTP server."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from applications.tools.errors import LimitExceeded
from applications.tools.server import Handler, Identity, LocalServer, ServerOptions

from api.contracts import MAX_API_BODY
from api.routes import build_router
from utils.pp_errors import APIRequestError
from .runtime import ParallaxApplication, SLUG, TITLE

CLIENT_DIR = Path(__file__).resolve().parent / "web"
IDENTITY = Identity(SLUG, TITLE)


class ParallaxHandler(Handler):
    """Preserve shared auth, routing, CSP and responses; tighten request framing."""

    timeout = 15

    def _api(self, path: str, query: dict[str, str]):
        # Reject ambiguous framing before the shared router constructs Request.
        # Header multiplicity is not retained by Request.headers.
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) > 1:
            self.close_connection = True
            raise APIRequestError("Unsupported or ambiguous request framing.")
        if lengths:
            length = lengths[0]
            if not re.fullmatch(r"[0-9]{1,10}", length):
                self.close_connection = True
                raise APIRequestError("Invalid Content-Length.")
            if int(length) > MAX_API_BODY:
                self.close_connection = True
                raise LimitExceeded("The request body is too large.")
        try:
            pairs = parse_qsl(urlsplit(self.path).query, keep_blank_values=True, max_num_fields=8)
        except ValueError as exc:
            raise APIRequestError("Too many query parameters.") from exc
        if len(pairs) != len(query):
            raise APIRequestError("Duplicate query parameters are not supported.")
        return super()._api(path, query)


class ParallaxServer(LocalServer):
    """Local only; use the shared HTTP handler and never serve the project root."""

    def __init__(self, app: ParallaxApplication, *, token: str, port: int = 0):
        if type(token) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
            raise ValueError("Invalid local access token.")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("Invalid local listening port.")
        super().__init__(app, IDENTITY, build_router(), ServerOptions(
            token=token, client_dir=CLIENT_DIR, host="127.0.0.1", port=port,
            max_body_bytes=MAX_API_BODY,
        ))
        # LocalServer sets the shared handler; replace it before serving any
        # requests with our small, compatible framing-only specialization.
        self.RequestHandlerClass = ParallaxHandler

    @property
    def launch_url(self) -> str:
        return f"{self.base_url}/?token={self.options.token}"
