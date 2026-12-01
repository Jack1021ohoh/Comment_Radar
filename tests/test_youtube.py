import asyncio

import httpx
import pytest

from radar_mcp import youtube
from radar_mcp.youtube import video_id_from_url


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/live/dQw4w9WgXcQ",
    "https://www.youtube.com/embed/dQw4w9WgXcQ",
    "dQw4w9WgXcQ",
])
def test_video_ids(url):
    assert video_id_from_url(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    "", "https://bsky.app/profile/x/post/y", "https://www.youtube.com/@somechannel",
    "https://evil.com/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/watch?v=short",
])
def test_not_videos(url):
    assert video_id_from_url(url) is None


def _client(responses: list[tuple[int, dict]]) -> tuple[httpx.AsyncClient, list]:
    """A client whose requests get these responses in turn, and the list of requests it made."""
    calls = []

    def answer(request):
        calls.append(request)
        status, body = responses[min(len(calls), len(responses)) - 1]
        return httpx.Response(status, json=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(answer)), calls


def _error(reason: str) -> dict:
    return {"error": {"errors": [{"reason": reason}]}}


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "test-key")
    monkeypatch.setattr(youtube, "RETRY_DELAYS", (0, 0))


def test_a_passing_youtube_failure_is_retried(no_wait):
    client, calls = _client([(400, _error("processingFailure")), (200, {"items": []})])
    assert asyncio.run(youtube._get(client, "commentThreads", videoId="x")) == {"items": []}
    assert len(calls) == 2


def test_a_lasting_youtube_failure_gives_up_after_three_tries(no_wait):
    client, calls = _client([(400, _error("processingFailure"))])
    with pytest.raises(youtube.YouTubeError, match="three times"):
        asyncio.run(youtube._get(client, "commentThreads", videoId="x"))
    assert len(calls) == 3


def test_quota_is_not_retried(no_wait):
    client, calls = _client([(403, _error("quotaExceeded"))])
    with pytest.raises(youtube.YouTubeError, match="quota"):
        asyncio.run(youtube._get(client, "commentThreads", videoId="x"))
    assert len(calls) == 1
