"""radar-mcp over real stdio, the way app.py runs it. The thread comes from a cache file, so nothing reaches YouTube."""

import asyncio
import json

from agent.pipeline import AGENT_TOOLS, RadarError, call, radar_server
from tests import synthetic

URL = "https://youtu.be/abcdefghijk"


def cached_thread(directory) -> dict:
    """A made-up thread with one scam reply chain, written where radar-mcp looks for cached threads."""
    t = synthetic.thread(synthetic.organic_thread(), synthetic.scam_reply_chain())
    (directory / "youtube_abcdefghijk.json").write_text(json.dumps(t), encoding="utf-8")
    return t


async def exercise(server) -> tuple:
    """The calls the pipeline makes, on a connected server."""
    visible = {tool.name for tool in await server.list_tools()}
    fetched = await call(server, "fetch_thread", {"url": URL})
    sentiment = await call(server, "analyze_sentiment", {"thread_id": fetched["thread_id"]})
    groups = await call(server, "find_groups", {"thread_id": fetched["thread_id"]})
    group = await call(server, "get_group", {"thread_id": fetched["thread_id"], "group_id": "G1"})
    try:
        await call(server, "fetch_thread", {"url": "https://bsky.app/profile/x/post/y"})
        error = None
    except RadarError as e:
        error = str(e)
    return visible, fetched, sentiment, groups, group, error


def check(t: dict, results: tuple) -> None:
    visible, fetched, sentiment, groups, group, error = results
    assert error == "Only YouTube video links are supported so far."  # the user sees the reason, not a crash message
    assert visible == set(AGENT_TOOLS)  # agents can't fetch or pull the whole report
    assert fetched["cached"] and fetched["comments_fetched"] == len(t["comments"])
    assert sentiment["model"] == "vader" and sentiment["distribution"]["n"] == len(t["comments"])
    assert len(groups["groups"]) == 1 and groups["groups"][0]["accounts"] == 6
    assert len(group["accounts"]) == 6 and all(a["account"].startswith("acct_") for a in group["accounts"])


def test_tools_over_stdio(monkeypatch, tmp_path):
    t = cached_thread(tmp_path)
    monkeypatch.setenv("CACHE_DIR", str(tmp_path))
    monkeypatch.delenv("RADAR_MCP_URL", raising=False)

    async def main():
        server = radar_server()
        await server.connect()
        try:
            return await exercise(server)
        finally:
            await server.cleanup()

    check(t, asyncio.run(main()))


def test_report_marks_the_channels_own_comments(monkeypatch, tmp_path):
    """The page tags the video's channel ("From the channel") among the top comments."""
    from radar_mcp import server

    t = synthetic.thread(synthetic.organic_thread())
    t["comments"][0]["author_id"] = t["video"]["channel_id"]
    (tmp_path / "youtube_abcdefghijk.json").write_text(json.dumps(t), encoding="utf-8")
    monkeypatch.setenv("CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(server.store, "_threads", {})  # this thread shares the video id the other tests use
    thread_id = asyncio.run(server.fetch_thread(URL))["thread_id"]
    creator = {c["id"] for c in server.report_data(thread_id)["comments"] if c["creator"]}
    assert creator == {t["comments"][0]["id"]}


def test_repeat_analysis_leaves_the_cache_file_alone(monkeypatch, tmp_path):
    """A cache that deletes files 30 days after their last write must not see a repeat analysis rewrite one."""
    from radar_mcp import server

    t = cached_thread(tmp_path)
    monkeypatch.setenv("CACHE_DIR", str(tmp_path))
    file = tmp_path / "youtube_abcdefghijk.json"

    async def main():
        await server.fetch_thread(URL)
        await server.analyze_sentiment(t["thread_id"])
        first = await server.find_groups(t["thread_id"])
        written = file.stat().st_mtime_ns
        server.store._threads.clear()  # as after a restart: the thread comes back from the file
        again = await server.find_groups(t["thread_id"])
        return first, again, written

    first, again, written = asyncio.run(main())
    assert first == again and len(first["groups"]) == 1
    assert file.stat().st_mtime_ns == written
