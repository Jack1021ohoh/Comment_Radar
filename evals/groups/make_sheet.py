"""Candidate groups from every cached section, for labelling: evals/groups/groups.csv (not committed).

    uv run python -m evals.groups.make_sheet [n_copy_paste]

Takes every reply_chain and steering group, and a sample of copy_paste groups weighted towards high scores
(the hard cases near the threshold). Comment text stays local: YouTube data must be deleted after 30 days.
"""

from __future__ import annotations

import csv
import datetime as dt
import glob
import json
import random
import sys
from pathlib import Path

from radar_mcp import signals

OUT = Path(__file__).with_name("groups.csv")
FEATURES = list(signals.WEIGHTS)


def all_groups() -> list[dict]:
    rows = []
    for path in sorted(glob.glob("data/cache/*.json")):
        t = json.loads(Path(path).read_text(encoding="utf-8"))
        found = signals.find_groups(t["video"], t["comments"], t["accounts"], {})
        by_id = {c["id"]: c for c in t["comments"]}
        unmask = {signals.mask(a): a for a in t["accounts"]}
        for g in found["groups"]:
            ages = []
            for m in g["accounts"]:
                created = signals.parse_time((t["accounts"].get(unmask.get(m)) or {}).get("created_at"))
                first = signals.parse_time(g["first_at"])
                if created and first:
                    ages.append((first - created).days)
            texts = [by_id[c]["text"].replace("\n", " ")[:160] for c in g["comment_ids"][:8]]
            rows.append({"gid": f"{t['video']['id']}:{'-'.join(g['accounts'])[:60]}", "video": t["video"]["title"][:80],
                         "pattern": g["pattern"], "score": g["score"], "n_accounts": g["n_accounts"],
                         "n_comments": g["n_comments"], "account_ages_days": " ".join(map(str, sorted(ages))),
                         **{f: g["features"][f] for f in FEATURES}, "comments": " || ".join(texts)})
    return rows


def main(n_copy: int = 120) -> None:
    rows = all_groups()
    rng = random.Random(0)
    keep = [r for r in rows if r["pattern"] != "copy_paste"]
    copy = [r for r in rows if r["pattern"] == "copy_paste"]
    # weight by score squared: more of the high-scoring look-alikes, still some low ones
    picked = set()
    while len(picked) < min(n_copy, len(copy)):
        picked.add(rng.choices(range(len(copy)), weights=[r["score"] ** 2 for r in copy])[0])
    keep += [copy[i] for i in sorted(picked)]
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["n", *keep[0], "label", "human_label"])
        w.writeheader()
        for i, r in enumerate(keep):
            w.writerow({"n": i, **r, "label": "", "human_label": ""})
    print(f"{len(rows)} groups in all; wrote {len(keep)} to {OUT}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 120)
