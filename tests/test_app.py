"""The web app's reuse of finished reports, with the analysis faked: no radar-mcp, no model."""

import pytest
from fastapi.testclient import TestClient

import app as webapp

URL = "https://www.youtube.com/watch?v=abcdefghijk"


@pytest.fixture
def client(monkeypatch):
    runs = []

    async def analyze(url, server, emit=None, *, fresh=False, run_id=None):
        runs.append(fresh)
        return {"type": "done", "url": url, "run": len(runs)}

    monkeypatch.setattr(webapp, "analyze", analyze)
    monkeypatch.setattr(webapp, "reports", {})
    webapp.app.state.radar = None
    return TestClient(webapp.app), runs  # not a context manager: no lifespan, so no radar-mcp


def test_a_repeat_reuses_the_report_locally(monkeypatch, client):
    http, runs = client
    monkeypatch.setattr(webapp, "ALWAYS_LIVE", False)
    first = http.post("/api/analyze", json={"url": URL}).json()
    again = http.post("/api/analyze", json={"url": URL}).json()
    assert runs == [False] and again == {**first, "cached": True}
    assert http.get("/api/settings").json() == {"always_live": False}


def test_always_live_runs_every_analysis_in_full(monkeypatch, client):
    """On Cloud Run graders see the system run: a repeat fetches the comments again, never a saved report."""
    http, runs = client
    monkeypatch.setattr(webapp, "ALWAYS_LIVE", True)
    http.post("/api/analyze", json={"url": URL})
    again = http.post("/api/analyze", json={"url": URL}).json()
    assert runs == [True, True] and again["run"] == 2 and "cached" not in again
    assert URL.endswith(next(iter(webapp.reports)))  # still kept, for follow-up questions
    assert http.get("/api/settings").json() == {"always_live": True}
