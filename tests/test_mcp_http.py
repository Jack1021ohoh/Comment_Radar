"""radar-mcp as its own service over HTTP, the way Cloud Run runs it: a real server process on a local port.
The thread comes from a cache file, and ID tokens are faked, so nothing reaches YouTube or Google."""

import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from agents.exceptions import UserError
from mcp import MCPError
from mcp.types import CONNECTION_CLOSED

from agent import remote
from agent.pipeline import RadarError, call, radar_server
from tests.test_mcp_stdio import URL, cached_thread, check, exercise

ROOT = Path(__file__).resolve().parent.parent


class RadarProcess:
    """`python -m radar_mcp.server --http` on a free port, which can be stopped and started again."""

    def __init__(self, cache: Path):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.env = {**os.environ, "CACHE_DIR": str(cache), "PORT": str(self.port)}
        self.proc = None

    def start(self):
        self.log = Path(self.env["CACHE_DIR"]) / f"server-{time.time_ns()}.log"
        self.proc = subprocess.Popen([sys.executable, "-m", "radar_mcp.server", "--http"], cwd=ROOT, env=self.env,
                                     stdout=subprocess.DEVNULL, stderr=self.log.open("w"))
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("radar-mcp did not start")

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(10)
            self.proc = None


@pytest.fixture
def radar(monkeypatch, tmp_path):
    thread = cached_thread(tmp_path)
    process = RadarProcess(tmp_path)  # reads PORT from its env, as on Cloud Run
    process.start()
    monkeypatch.setenv("RADAR_MCP_URL", process.url)
    yield process, thread
    process.stop()


def test_tools_over_http(radar):
    _, thread = radar

    async def main():
        server = radar_server()
        assert isinstance(server, remote.ReconnectingHttp)
        await server.connect()
        try:
            return await exercise(server)
        finally:
            await server.cleanup()

    check(thread, asyncio.run(main()))


def test_sentiment_model_loads_at_start(radar):
    """As a service, radar-mcp loads the sentiment model before the first analysis asks for it."""
    process, _ = radar
    deadline = time.time() + 30
    while "sentiment model ready" not in process.log.read_text() and time.time() < deadline:
        time.sleep(0.1)
    assert "sentiment model ready" in process.log.read_text()


def test_survives_restart_and_outage(radar):
    """Stateless HTTP survives a restart; an outage is a plain message, and the next call after it reconnects."""
    process, _ = radar

    async def main():
        server = radar_server()
        await server.connect()
        try:
            first = await call(server, "fetch_thread", {"url": URL})
            process.stop()
            process.start()
            after_restart = await call(server, "fetch_thread", {"url": URL})
            process.stop()
            with pytest.raises(RadarError, match="unavailable"):
                await call(server, "fetch_thread", {"url": URL})
            with pytest.raises(RadarError, match="unavailable"):  # still down: the reconnect fails cleanly too
                await call(server, "fetch_thread", {"url": URL})
            process.start()
            back = await call(server, "fetch_thread", {"url": URL})
            return first, after_restart, back
        finally:
            await server.cleanup()

    first, after_restart, back = asyncio.run(main())
    assert first["thread_id"] == after_restart["thread_id"] == back["thread_id"]


def test_app_starts_before_radar_mcp(monkeypatch):
    """Cloud Run may start the app while radar-mcp is down: the first call connects instead."""
    monkeypatch.setenv("RADAR_MCP_URL", "http://127.0.0.1:9/mcp")  # nothing listens on port 9

    async def main():
        server = radar_server()
        with pytest.raises(UserError):
            await server.connect()
        with pytest.raises(RadarError, match="unavailable"):
            await call(server, "thread_overview", {"thread_id": "youtube:abcdefghijk"})
        await server.cleanup()

    asyncio.run(main())


def test_token_only_on_https(monkeypatch):
    monkeypatch.setenv("RADAR_MCP_URL", "http://localhost:8001/mcp")
    assert "auth" not in radar_server().params
    monkeypatch.setenv("RADAR_MCP_URL", "https://radar-mcp-abc-uc.a.run.app/mcp")
    auth = radar_server().params["auth"]
    assert isinstance(auth, remote.IdTokenAuth) and auth.audience == "https://radar-mcp-abc-uc.a.run.app"
    monkeypatch.setenv("RADAR_MCP_AUDIENCE", "custom-audience")
    assert radar_server().params["auth"].audience == "custom-audience"


def test_id_token_is_reused_then_renewed(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(remote.time, "time", lambda: now[0])
    fetched = []

    def fake_fetch(audience):
        fetched.append(audience)
        return f"token{len(fetched)}", now[0] + 3600

    auth = remote.IdTokenAuth("https://radar-mcp.run.app", fetch=fake_fetch)

    async def header():
        import httpx2
        request = httpx2.Request("POST", "https://radar-mcp.run.app/mcp")
        flow = auth.async_auth_flow(request)
        sent = await flow.__anext__()
        return sent.headers["Authorization"]

    assert asyncio.run(header()) == "Bearer token1"
    now[0] += 3000  # 10 minutes left: still good
    assert asyncio.run(header()) == "Bearer token1"
    now[0] += 400  # inside the last 5 minutes: renewed
    assert asyncio.run(header()) == "Bearer token2"
    assert fetched == ["https://radar-mcp.run.app"] * 2


def test_which_errors_mean_the_connection_died():
    assert remote.connection_lost(MCPError(CONNECTION_CLOSED, "Connection closed"))
    assert remote.connection_lost(UserError("Failed to call tool 'x' on MCP server 'radar': Connection lost. ..."))
    assert not remote.connection_lost(MCPError(-32602, "Invalid params"))
    assert not remote.connection_lost(UserError("Failed to call tool 'x' on MCP server 'radar': Connection timeout."))
    assert remote.unreachable(UserError("Failed to connect to MCP server 'radar': Could not reach the server."))
