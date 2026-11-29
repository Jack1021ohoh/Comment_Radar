"""Does find_groups catch known trolls? A recall check on Reddit comments by accounts Reddit identified as
Russian Internet Research Agency trolls (Reddit's 2018 transparency release, via Zannettou et al. 2019,
zenodo.org/records/2558433, CC BY 4.0). Evaluation only, no training: Reddit's terms bar training on its data.

    uv run python -m evals.groups.reddit_trolls

Expects data/external/trolls/data/{reddit_troll_comments,troll_account_data}.txt (not committed).
Each Reddit thread where 3+ trolls commented is mixed into a cached YouTube comment section (real organic
background): troll comments keep their text, reply links between trolls and relative timing, shifted into the
section's time range; account creation dates shift by the same amount, so ages at comment time stay true.
Counts a thread as caught when one group holds 3+ of its trolls and is mostly trolls.
"""

from __future__ import annotations

import datetime as dt
import glob
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from radar_mcp import signals

DATA = Path("data/external/trolls/data")
MIN_SCORE = 0.5


def load() -> tuple[dict[str, list[dict]], dict[str, float]]:
    comments = [json.loads(l) for l in (DATA / "reddit_troll_comments.txt").open() if l.strip()]
    created = {}
    for line in (DATA / "troll_account_data.txt").open():
        if line.strip():
            d = json.loads(line)
            d = d.get("data", d)
            if d.get("name") and d.get("created_utc"):
                created[d["name"]] = float(d["created_utc"])
    by_thread = defaultdict(list)
    for c in comments:
        by_thread[c["link_id"]].append(c)
    return {k: v for k, v in by_thread.items() if len({c["author"] for c in v}) >= 3}, created


def iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat().replace("+00:00", "Z")


def mix(trolls: list[dict], created: dict[str, float], section: dict, rng: random.Random) -> tuple[list, dict]:
    times = [signals.parse_time(c.get("published_at")) for c in section["comments"]]
    times = sorted(t for t in times if t)
    start = rng.uniform(times[0].timestamp(), times[-1].timestamp())
    shift = start - min(float(c["created_utc"]) for c in trolls)
    ids = {"t1_" + c["id"]: c for c in trolls}

    def root(c: dict) -> dict:
        while c["parent_id"] in ids:
            c = ids[c["parent_id"]]
        return c

    comments = list(section["comments"])
    accounts = dict(section["accounts"])
    for c in trolls:
        aid = f"UC_troll_{c['author']}"
        made = created.get(c["author"])
        accounts[aid] = {"id": aid, "created_at": iso(made + shift) if made else None, "subscriber_count": 0,
                         "video_count": 0, "view_count": 0, "country": None}
        r = root(c)
        comments.append({"id": f"troll_{c['id']}", "thread_id": f"troll_{r['id']}",
                         "parent_id": f"troll_{ids[c['parent_id']]['id']}" if c["parent_id"] in ids else None,
                         "author_id": aid, "author_name": "x", "text": c["body"],
                         "published_at": iso(float(c["created_utc"]) + shift), "like_count": 0})
    return comments, accounts


def main() -> None:
    threads, created = load()
    sections = sorted(glob.glob("data/cache/*.json"))
    rng = random.Random(0)
    caught = sent = 0
    scores, missed_why = [], Counter()
    for key, trolls in sorted(threads.items()):
        section = json.loads(Path(rng.choice(sections)).read_text(encoding="utf-8"))
        comments, accounts = mix(trolls, created, section, rng)
        found = signals.find_groups(section["video"], comments, accounts, {})
        unmask = {signals.mask(a): a for a in accounts}
        best = None
        for g in found["groups"]:
            n = sum(unmask[m].startswith("UC_troll_") for m in g["accounts"])
            if n >= 3 and n >= len(g["accounts"]) / 2 and (best is None or g["score"] > best["score"]):
                best = g
        if best:
            caught += 1
            sent += best["score"] >= MIN_SCORE
            scores.append(best["score"])
        else:
            authors = {c["author"] for c in trolls}
            young = sum(1 for a in authors if a in created and
                        min(float(c["created_utc"]) for c in trolls if c["author"] == a) - created[a] < signals.YOUNG_DAYS * 86400)
            missed_why["mostly young accounts" if young >= len(authors) / 2 else "mostly old accounts"] += 1
    n = len(threads)
    print(f"{n} Reddit threads with 3+ known trolls, each mixed into a real YouTube section\n")
    print(f"caught as a group:          {caught}/{n} ({caught / n:.0%})")
    print(f"caught and score >= {MIN_SCORE}:    {sent}/{n} ({sent / n:.0%})")
    if scores:
        print(f"score of caught groups:     median {sorted(scores)[len(scores) // 2]:.2f}")
    print(f"missed: {dict(missed_why)}")


if __name__ == "__main__":
    main()
