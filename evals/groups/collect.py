"""Fetch real YouTube comment sections for the group eval, into data/cache/ (deleted after 30 days, as the app does).

    uv run python -m evals.groups.collect <per_topic> <topic> [<topic> ...]

Each topic costs one search (100 units); each video about 120 units. Picks recent videos (last 30 days)
with at least 1,000 comments that aren't cached yet. Uses YOUTUBE_API_KEY from .env. No model calls.
"""

from __future__ import annotations

import asyncio
import os
import datetime as dt
import sys

import httpx
from dotenv import load_dotenv

load_dotenv(".env")

from radar_mcp import store, youtube  # noqa: E402

MIN_COMMENTS = int(os.environ.get("MIN_COMMENTS", 1000))
MAX_COMMENTS = 3000


async def pick(client: httpx.AsyncClient, topic: str, n: int) -> list[str]:
    after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    found = await youtube._get(client, "search", part="id", q=topic, type="video", order="relevance",
                               publishedAfter=after, maxResults=25, relevanceLanguage="en")
    ids = [i["id"]["videoId"] for i in found.get("items", [])]
    stats = await youtube._get(client, "videos", part="statistics", id=",".join(ids))
    counts = {v["id"]: int(v["statistics"].get("commentCount", 0)) for v in stats.get("items", [])}
    fresh = [i for i in ids if counts.get(i, 0) >= MIN_COMMENTS and store.get(f"youtube:{i}") is None]
    return fresh[:n]


async def main(per_topic: int, topics: list[str]) -> None:
    async with httpx.AsyncClient(timeout=30) as client:
        for topic in topics:
            try:
                vids = await pick(client, topic, per_topic)
            except (youtube.YouTubeError, httpx.HTTPError) as e:
                print("stopped:", e); return
            for vid in vids:
                try:
                    data = await youtube.fetch_thread(vid, MAX_COMMENTS)
                except (youtube.YouTubeError, httpx.HTTPError) as e:
                    print("stopped:", e); return
                store.put({"thread_id": f"youtube:{vid}", "platform": "youtube",
                           "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(), **data})
                print(f"{topic:12} {vid}  {len(data['comments']):5} comments  {data['video']['title'][:60]}", flush=True)


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]), sys.argv[2:]))
