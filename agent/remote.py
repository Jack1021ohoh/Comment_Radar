"""Connecting to radar-mcp on its own Cloud Run service.

radar-mcp is private: Cloud Run lets a request in only with a Google ID token for an account that holds
Cloud Run Invoker on it (the app's service account). IdTokenAuth puts that token on every request and gets
a new one before it expires (they last an hour). On Cloud Run the token comes from the service account
through the metadata server, so there is no key file.

Only https URLs get a token. http://localhost is radar-mcp started by hand, or `gcloud run services proxy`,
which adds your own credentials itself (a user login can't mint an ID token for a service).

radar-mcp serves stateless HTTP, so it can restart under the app. But once one request fails because it was
down, the MCP client's connection stays dead even after it is back. ReconnectingHttp reconnects and retries
that call once. A timeout is not retried: the call may still be running there (analyze_sentiment takes minutes).
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from urllib.parse import urlsplit

import httpx2
from agents.exceptions import UserError
from agents.mcp import MCPServerStreamableHttp
from mcp import MCPError
from mcp.types import CONNECTION_CLOSED

log = logging.getLogger("radar")

REFRESH_BEFORE = 300  # seconds before expiry to get a new token
DEAD = ("Connection lost", "Server not initialized")  # the SDK's UserError messages for a dead connection
UNREACHABLE = "Failed to connect to MCP server"  # and for a reconnect that found radar-mcp still down


def audience_of(url: str) -> str:
    """Cloud Run accepts the service's base URL as the token audience. RADAR_MCP_AUDIENCE overrides it."""
    parts = urlsplit(url)
    return os.environ.get("RADAR_MCP_AUDIENCE") or f"{parts.scheme}://{parts.netloc}"


def needs_token(url: str) -> bool:
    return urlsplit(url).scheme == "https"


def _fetch(audience: str) -> tuple[str, float]:
    """(token, expiry as a unix time)."""
    import google.auth.transport.requests
    from google.auth import jwt
    from google.oauth2 import id_token

    token = id_token.fetch_id_token(google.auth.transport.requests.Request(), audience)
    return token, float(jwt.decode(token, verify=False)["exp"])


class IdTokenAuth(httpx2.Auth):
    """Authorization: Bearer <Google ID token for audience>, renewed REFRESH_BEFORE seconds before it expires."""

    def __init__(self, audience: str, fetch=_fetch):
        self.audience = audience
        self._fetch = fetch
        self._token: str | None = None
        self._expires = 0.0
        self._lock = threading.Lock()

    def _stale(self) -> bool:
        return self._token is None or time.time() > self._expires - REFRESH_BEFORE

    def token(self) -> str:
        with self._lock:
            if self._stale():
                self._token, self._expires = self._fetch(self.audience)
            return self._token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self.token()}"
        yield request

    async def async_auth_flow(self, request):
        # Fetching blocks on the metadata server, about once an hour: keep it off the event loop.
        token = await asyncio.to_thread(self.token) if self._stale() else self._token
        request.headers["Authorization"] = f"Bearer {token}"
        yield request


def connection_lost(e: BaseException) -> bool:
    """The MCP connection is dead (radar-mcp was down or restarted), as opposed to a tool error or a timeout."""
    if isinstance(e, MCPError):
        return e.code == CONNECTION_CLOSED
    if isinstance(e, UserError):
        return any(text in str(e) for text in DEAD)
    return isinstance(e, (httpx2.ConnectError, ConnectionError))


def unreachable(e: BaseException) -> bool:
    """radar-mcp can't be reached right now: say so to the user rather than show a stack of SDK errors."""
    return connection_lost(e) or (isinstance(e, UserError) and UNREACHABLE in str(e))


class ReconnectingHttp(MCPServerStreamableHttp):
    """MCPServerStreamableHttp that reconnects once when the connection has died, then retries the call."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._reconnecting = asyncio.Lock()
        self._generation = 0  # bumped on each reconnect, so concurrent failures reconnect only once

    async def _reconnect(self, seen: int) -> None:
        async with self._reconnecting:
            if self._generation != seen:
                return  # another call already reconnected
            log.warning("radar-mcp connection lost; reconnecting")
            try:
                await self.cleanup()
            except Exception:
                pass  # the old connection is dead anyway
            await self.connect()
            self._generation += 1

    async def _again(self, attempt):
        seen = self._generation
        try:
            return await attempt()
        except Exception as e:
            if not connection_lost(e):
                raise
        await self._reconnect(seen)
        return await attempt()

    async def call_tool(self, tool_name, arguments, meta=None):
        return await self._again(lambda: super(ReconnectingHttp, self).call_tool(tool_name, arguments, meta))

    async def list_tools(self, run_context=None, agent=None):
        return await self._again(lambda: super(ReconnectingHttp, self).list_tools(run_context, agent))
