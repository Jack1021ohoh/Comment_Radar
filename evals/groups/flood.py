"""Check the flood test on real sections: the labelled groups (groups.csv) and every cached section.

    uv run python -m evals.groups.flood            # the current thresholds
    uv run python -m evals.groups.flood --sweep    # also try other thresholds, one at a time (slower)

Flood groups skip MIN_SCORE and go first in line for the agents (agent/pipeline.py: to_investigate,
pick_candidates), so a flood test that fires on innocent look-alikes costs agent runs and can push a real group
out of the top MAX_INVESTIGATED. This prints, for the labelled groups and for the sections as a whole:

    flooded point       labelled groups holding a comment in a flooded talking point (flood_share > 0)
    pass the bar        score >= MIN_SCORE or a flood group: the README's "kept" and "sent" numbers
    reviewed            in the top MAX_INVESTIGATED of their section, flood groups first
    pushed out          passed the bar, but lost its review place to a flood group
    flood groups        new groups made of a flooded point's accounts; they are not in groups.csv

and writes evals/groups/floods.csv (not committed: YouTube data) with every flood group, to label like
groups.csv. Free: no network, no model. find_groups runs without sentiment or stances, as in make_sheet.py.
"""

from __future__ import annotations

import csv
import glob
import json
import sys
from contextlib import contextmanager
from pathlib import Path

from agent import pipeline
from radar_mcp import signals

HERE = Path(__file__).parent
LABELS = HERE / "groups.csv"
OUT = HERE / "floods.csv"
SWEEP = {
    "FLOOD_P_VALUE": (1e-3, 1e-5, 1e-6),
    "MIN_FLOOD_LIFT": (3.0, 8.0, 12.0),
    "POINT_SIMILARITY": (0.55, 0.75),
}


def gid(video_id: str, accounts: list[str]) -> str:
    """The group id make_sheet.py writes."""
    return f"{video_id}:{'-'.join(accounts)[:60]}"


def load_labels(path: Path = LABELS) -> dict[str, str]:
    """gid -> coordinated or innocent. The human label wins; unsure and empty rows are left out."""
    out = {}
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            label = (row.get("human_label") or row.get("label") or "").strip().lower()
            if label in ("coordinated", "innocent"):
                out[row["gid"]] = label
    return out


def load_sections(pattern: str = "data/cache/*.json") -> list[dict]:
    return [json.loads(Path(p).read_text(encoding="utf-8")) for p in sorted(glob.glob(pattern))]


def match(video_id: str, group: dict, labels: dict[str, str]) -> str | None:
    """The labelled gid of this group. Exact first; else a labelled group of the same video whose (complete) masked
    ids in the gid all belong to this group, in case membership moved a little since labelling."""
    exact = gid(video_id, group["accounts"])
    if exact in labels:
        return exact
    mine = set(group["accounts"])
    for g in labels:
        vid, _, ids = g.partition(":")
        if vid != video_id:
            continue
        full = [a for a in ids.split("-") if len(a) == len("acct_") + 6]
        if full and set(full) <= mine:
            return g
    return None


@contextmanager
def thresholds(**values):
    old = {k: getattr(signals, k) for k in values}
    for k, v in values.items():
        setattr(signals, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(signals, k, v)


def run(sections: list[dict], labels: dict[str, str]) -> dict:
    """One pass over every section with the thresholds now in signals."""
    rows, floods, flooded_sections = [], [], 0
    for t in sections:
        found = signals.find_groups(t["video"], t["comments"], t["accounts"], {})
        groups = found["groups"]
        reviewed = {id(g) for g in pipeline.pick_candidates(groups)}
        without_floods = {id(g) for g in pipeline.pick_candidates([g for g in groups if g["pattern"] != "flood"])}
        vid = t["video"]["id"]
        has_flood = False
        for g in groups:
            if g["pattern"] == "flood":
                has_flood = True
                floods.append({"section": t, "group": g, "points": found.get("points") or [], "reviewed": id(g) in reviewed})
                continue
            key = match(vid, g, labels)
            if key is None:
                continue
            rows.append({"gid": key, "label": labels[key], "flood_share": g["features"].get("flood_share", 0.0),
                         "bar": pipeline.to_investigate(g), "reviewed": id(g) in reviewed,
                         "pushed_out": id(g) in without_floods and id(g) not in reviewed})
        flooded_sections += has_flood
    return {"rows": rows, "floods": floods, "flooded_sections": flooded_sections, "sections": len(sections)}


def summary(result: dict) -> dict:
    out = {}
    for label in ("coordinated", "innocent"):
        rs = [r for r in result["rows"] if r["label"] == label]
        out[label] = {"n": len(rs), **{k: sum(1 for r in rs if (r[k] > 0 if k == "flood_share" else r[k]))
                                       for k in ("flood_share", "bar", "reviewed", "pushed_out")}}
    out["floods"] = len(result["floods"])
    out["floods_reviewed"] = sum(f["reviewed"] for f in result["floods"])
    out["flooded_sections"] = result["flooded_sections"]
    out["sections"] = result["sections"]
    return out


def report(s: dict, n_labels: int) -> str:
    c, i = s["coordinated"], s["innocent"]
    lines = [f"{c['n'] + i['n']} of {n_labels} labelled groups found again ({c['n']} coordinated, {i['n']} innocent)",
             f"MIN_SCORE {pipeline.MIN_SCORE}, MAX_INVESTIGATED {pipeline.MAX_INVESTIGATED}; FLOOD_P_VALUE "
             f"{signals.FLOOD_P_VALUE:g}, MIN_FLOOD_LIFT {signals.MIN_FLOOD_LIFT:g}, POINT_SIMILARITY {signals.POINT_SIMILARITY:g}",
             "",
             f"{'':34}{'coordinated':>14}{'innocent':>12}"]
    for key, name in (("flood_share", "holds a flooded point"), ("bar", "pass the bar (sent to agents)"),
                      ("reviewed", f"reviewed (top {pipeline.MAX_INVESTIGATED}, floods first)"),
                      ("pushed_out", "pushed out by a flood group")):
        lines.append(f"{name:34}{c[key]:>9}/{c['n']:<4}{i[key]:>7}/{i['n']:<4}")
    lines += ["", f"flood groups: {s['floods']} in {s['flooded_sections']} of {s['sections']} sections; "
                  f"{s['floods_reviewed']} of them reviewed (not labelled: see {OUT.name})"]
    return "\n".join(lines)


def ages(t: dict, g: dict) -> str:
    unmask = {signals.mask(a): a for a in t["accounts"]}
    first = signals.parse_time(g["first_at"])
    out = []
    for m in g["accounts"]:
        created = signals.parse_time((t["accounts"].get(unmask.get(m)) or {}).get("created_at"))
        if created and first:
            out.append((first - created).days)
    return " ".join(map(str, sorted(out)))


def write_sheet(floods: list[dict], path: Path = OUT) -> None:
    fields = ["n", "gid", "video", "score", "reviewed", "n_accounts", "n_comments", "account_ages_days",
              "terms", "why", "comments", "label", "human_label"]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for n, fl in enumerate(floods):
            t, g = fl["section"], fl["group"]
            by_id = {c["id"]: c for c in t["comments"]}
            point = next((p for p in fl["points"] if p.get("id") == g["features"].get("flood_point")), {})
            w.writerow({"n": n, "gid": gid(t["video"]["id"], g["accounts"]), "video": t["video"]["title"][:80],
                        "score": g["score"], "reviewed": fl["reviewed"], "n_accounts": g["n_accounts"],
                        "n_comments": g["n_comments"], "account_ages_days": ages(t, g),
                        "terms": " ".join(point.get("terms") or []), "why": " | ".join(point.get("why") or []),
                        "comments": " || ".join(by_id[c]["text"].replace("\n", " ")[:160] for c in g["comment_ids"][:8]),
                        "label": "", "human_label": ""})


def main(sweep: bool = False) -> None:
    labels = load_labels(LABELS)
    sections = load_sections()
    print(f"{len(sections)} cached sections, {len(labels)} labelled groups\n", file=sys.stderr)
    result = run(sections, labels)
    print(report(summary(result), len(labels)))
    write_sheet(result["floods"], OUT)
    print(f"wrote {OUT}")
    if not sweep:
        return
    print(f"\n{'threshold':26}{'coord flooded':>14}{'innoc flooded':>14}{'innoc sent':>11}"
          f"{'coord reviewed':>15}{'pushed out':>11}{'flood groups':>13}")
    for name, values in SWEEP.items():
        for v in values:
            with thresholds(**{name: v}):
                s = summary(run(sections, labels))
            c, i = s["coordinated"], s["innocent"]
            print(f"{name + ' ' + format(v, 'g'):26}{c['flood_share']:>10}/{c['n']:<3}{i['flood_share']:>10}/{i['n']:<3}"
                  f"{i['bar']:>7}/{i['n']:<3}{c['reviewed']:>11}/{c['n']:<3}{c['pushed_out']:>11}"
                  f"{s['floods']:>8} in {s['flooded_sections']}", flush=True)


if __name__ == "__main__":
    main(sweep="--sweep" in sys.argv[1:])
