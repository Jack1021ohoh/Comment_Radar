"""evals/groups/flood.py on made-up sections: labelled groups are found again, flood groups are counted and written."""

import csv
import json

from evals.groups import flood
from radar_mcp import signals
from tests import synthetic


def write_labels(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["gid", "label", "human_label"])
        w.writeheader()
        w.writerows(rows)


def test_flood_eval_counts_labelled_and_flood_groups(tmp_path):
    t = synthetic.thread(synthetic.organic_thread(80), synthetic.copy_paste_group(6), synthetic.term_flood(20))
    (tmp_path / "youtube_abcdefghijk.json").write_text(json.dumps(t), encoding="utf-8")
    groups = signals.find_groups(t["video"], t["comments"], t["accounts"], {})["groups"]
    copy = next(g for g in groups if g["pattern"] != "flood")
    # The labeller said innocent; a human overruled. Unsure rows are left out.
    write_labels(tmp_path / "groups.csv", [
        {"gid": flood.gid("abcdefghijk", copy["accounts"]), "label": "innocent", "human_label": "coordinated"},
        {"gid": "abcdefghijk:acct_000000-acct_111111", "label": "unsure", "human_label": ""}])

    labels = flood.load_labels(tmp_path / "groups.csv")
    assert list(labels.values()) == ["coordinated"]
    result = flood.run(flood.load_sections(str(tmp_path / "*.json")), labels)
    s = flood.summary(result)
    assert s["coordinated"]["n"] == 1 and s["innocent"]["n"] == 0
    assert s["floods"] >= 1 and s["flooded_sections"] == 1
    assert "1 of 1 labelled groups found again" in flood.report(s, len(labels))

    flood.write_sheet(result["floods"], tmp_path / "floods.csv")
    with (tmp_path / "floods.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == s["floods"] and "zorvex" in rows[0]["terms"].lower()


def test_flood_eval_matches_when_membership_grew():
    labels = {"vid:acct_aaaaaa-acct_bbbbbb-acct_cccccc": "coordinated"}
    group = {"accounts": ["acct_aaaaaa", "acct_bbbbbb", "acct_cccccc", "acct_dddddd"]}
    assert flood.match("vid", group, labels) == "vid:acct_aaaaaa-acct_bbbbbb-acct_cccccc"
    assert flood.match("other", group, labels) is None


def test_thresholds_are_restored():
    before = signals.MIN_FLOOD_LIFT
    with flood.thresholds(MIN_FLOOD_LIFT=99.0):
        assert signals.MIN_FLOOD_LIFT == 99.0
    assert signals.MIN_FLOOD_LIFT == before
