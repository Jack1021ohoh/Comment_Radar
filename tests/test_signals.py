import datetime as dt

from radar_mcp import signals
from radar_mcp.signals import find_groups, mask
from tests import synthetic


def run(t: dict, sentiments: dict | None = None) -> dict:
    return signals.find_groups(t["video"], t["comments"], t["accounts"], sentiments or {})


def test_organic_section_has_no_groups():
    result = run(synthetic.thread(synthetic.organic_thread()))
    assert result["groups"] == []
    assert result["baseline"]["grouped_comment_share"] == 0


def test_finds_scam_reply_chain_and_template_group():
    scam, tpl = synthetic.scam_reply_chain(), synthetic.copy_paste_group()
    result = run(synthetic.thread(synthetic.organic_thread(), scam, tpl))
    found = {frozenset(g["accounts"]): g for g in result["groups"]}
    scam_accounts = frozenset(signals.mask(a) for a in scam[1])
    tpl_accounts = frozenset(signals.mask(a) for a in tpl[1])
    assert set(found) == {scam_accounts, tpl_accounts}
    assert found[scam_accounts]["pattern"] == "reply_chain"
    assert found[tpl_accounts]["pattern"] == "copy_paste"
    assert found[tpl_accounts]["features"]["text_similarity"] > 0.8
    assert found[scam_accounts]["features"]["young_share"] == 1.0
    assert all(g["score"] >= 0.5 for g in result["groups"])
    assert [g["id"] for g in result["groups"]] == ["G1", "G2"]


def test_creator_replies_are_not_a_group():
    t = synthetic.thread(synthetic.organic_thread())
    for i, c in enumerate(t["comments"][:5]):
        c["author_id"] = "UC_creator"  # the video's own channel answering viewers
        c["text"] = "Thanks so much for watching, glad it helped you out!"
    assert run(t)["groups"] == []


def test_short_identical_comments_are_ignored():
    t = synthetic.thread(synthetic.organic_thread())
    for c in t["comments"][:10]:
        c["text"] = "first!"
    assert run(t)["groups"] == []


def test_sentiment_split_between_grouped_and_organic():
    t = synthetic.thread(synthetic.organic_thread(), synthetic.copy_paste_group())
    sentiments = {c["id"]: ("negative" if c["id"].startswith("tpl") else "neutral") for c in t["comments"]}
    result = run(t, sentiments)
    assert result["sentiment"]["grouped"]["negative"] == 1.0
    assert result["sentiment"]["organic"]["negative"] == 0.0
    assert result["groups"][0]["features"]["sentiment_uniformity"] == 1.0


def test_timeline_counts_every_comment():
    t = synthetic.thread(synthetic.organic_thread(), synthetic.copy_paste_group())
    tl = run(t)["timeline"]
    assert sum(b["total"] for b in tl["bins"]) == len(t["comments"])
    assert len(tl["bins"]) <= signals.MAX_BINS
    assert sum(sum(b["groups"].values()) for b in tl["bins"]) == 5


def test_names_never_appear():
    t = synthetic.thread(synthetic.organic_thread(), synthetic.scam_reply_chain())
    text = str(run(t))
    assert "Person 1" not in text and "UC_org_1" not in text


def test_busy_thread_of_real_viewers_is_not_a_group():
    """A 200-reply thread with young accounts at the section's usual rate (5%) links no one."""
    comments, accounts = synthetic.organic_thread(400)
    for i, c in enumerate(comments[:200]):
        c.update(thread_id="hot", parent_id="hot", published_at=synthetic._iso(synthetic.T0 + dt.timedelta(seconds=15 * i)))
    for i in range(0, 400, 20):  # every 20th account is young: 10 in the hot thread, 10 elsewhere
        accounts[comments[i]["author_id"]]["created_at"] = synthetic._iso(synthetic.T0 - dt.timedelta(days=30))
    result = find_groups(synthetic.VIDEO, comments, accounts, {})
    assert result["groups"] == []


def test_young_accounts_crowding_a_busy_thread_are_a_group():
    """The same busy thread, plus 6 young accounts piling on within 3 minutes (the pace of the rings seen on
    YouTube): they stand out. Spread thinly over a busy thread, age alone wouldn't show them; text has to."""
    comments, accounts = synthetic.organic_thread(400)
    for i, c in enumerate(comments[:200]):
        c.update(thread_id="hot", parent_id="hot", published_at=synthetic._iso(synthetic.T0 + dt.timedelta(seconds=15 * i)))
    for i in range(0, 400, 20):
        accounts[comments[i]["author_id"]]["created_at"] = synthetic._iso(synthetic.T0 - dt.timedelta(days=30))
    ring, ring_accounts = synthetic.scam_reply_chain(6, start=synthetic.T0 + dt.timedelta(minutes=20))
    for i, c in enumerate(ring):
        c.update(thread_id="hot", parent_id="hot",
                 published_at=synthetic._iso(synthetic.T0 + dt.timedelta(minutes=20, seconds=30 * i)))
    result = find_groups(synthetic.VIDEO, comments + ring, {**accounts, **ring_accounts}, {})
    ring_ids = {mask(a) for a in ring_accounts}
    assert any(ring_ids <= set(g["accounts"]) for g in result["groups"])


SIDES = [{"id": "S1", "label": "It is corrupt"}, {"id": "S2", "label": "It is fine"}]


def corrupt_stances(comments):
    return {c["id"]: "S1" if "corrupt" in c["text"] else "neutral" for c in comments}


def test_new_accounts_pushing_one_side_are_a_steering_group():
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.steering_wave(15))
    result = find_groups(t["video"], t["comments"], t["accounts"], {}, corrupt_stances(t["comments"]), SIDES)
    s1 = next(r for r in result["stance"]["rows"] if r["stance"] == "S1")
    assert result["stance"]["pushed"] == ["S1"]
    assert s1["new"]["accounts"] == 15 and s1["established"]["accounts"] == 0 and s1["p_value"] < 0.01
    steering = [g for g in result["groups"] if g["pattern"] == "steering"]
    assert len(steering) == 1 and steering[0]["n_accounts"] == 15
    assert steering[0]["features"]["stance_push"] == 1.0


def test_overall_split_weights_the_sample_by_how_many_commenters_it_stands_for():
    """All 15 new accounts are labelled but only 30 of 300 established ones: the 15 stand for 15 commenters,
    the 30 for 300."""
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.steering_wave(15))
    stances = {c["id"]: "S1" for c in t["comments"] if c["id"].startswith("wave")}
    sampled = [c for c in t["comments"] if c["id"].startswith("org")][::10]
    stances |= {c["id"]: "S2" if i % 2 else "neutral" for i, c in enumerate(sampled)}
    stance = find_groups(t["video"], t["comments"], t["accounts"], {}, stances, SIDES)["stance"]
    overall = {r["stance"]: r["overall"]["share"] for r in stance["rows"]}
    assert stance["commenters"] == 315
    assert overall["S1"] == round(15 / 315, 3)  # a plain count of labelled accounts would say 15 / 45
    assert overall["S2"] == overall["neutral"] == round(150 / 315, 3)
    assert overall["off_topic"] == overall["promotion"] == 0.0


def test_comment_kinds_are_weighted_by_how_many_comments_each_kind_of_account_wrote():
    """15 new accounts' comments all labelled (all questions); 30 of 300 established ones (all praise)."""
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.steering_wave(15))
    kinds = {c["id"]: "question" for c in t["comments"] if c["id"].startswith("wave")}
    kinds |= {c["id"]: "praise" for c in [c for c in t["comments"] if c["id"].startswith("org")][::10]}
    split = signals.kind_split(t["comments"], t["accounts"], kinds)
    share = {r["kind"]: r["share"] for r in split["rows"]}
    assert split["labelled"] == 45 and split["comments"] == 315
    assert share["question"] == round(15 / 315, 3) and share["praise"] == round(300 / 315, 3)  # not 15/45 and 30/45
    assert share["complaint"] == 0.0


def test_new_accounts_sharing_the_crowd_view_are_not_steering():
    """Half of everyone says "corrupt", new accounts included: a popular view, not a push."""
    comments, accounts = synthetic.organic_thread(300)
    wave, wave_accounts = synthetic.steering_wave(16)
    for c in comments[::2]:
        c["text"] += " corrupt"
    for c in wave[::2]:
        c["text"] = c["text"].replace("corrupt", "fine")
    all_comments, all_accounts = comments + wave, {**accounts, **wave_accounts}
    result = find_groups(synthetic.VIDEO, all_comments, all_accounts, {}, corrupt_stances(all_comments), SIDES)
    assert result["stance"]["pushed"] == []
    assert not [g for g in result["groups"] if g["pattern"] == "steering"]


# Talking points and floods

def test_a_name_slipped_into_varied_comments_within_minutes_is_a_flood():
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.term_flood(20))
    result = find_groups(t["video"], t["comments"], t["accounts"], {})
    point = result["points"][0]
    assert point["kind"] == "term" and point["terms"][0] == "Zorvex" and point["flood"]  # as people write it
    assert point["n_accounts"] == 20 and point["timing"]["window_minutes"] == 5
    assert "“Zorvex”" in point["why"][0]
    flood = [g for g in result["groups"] if g["pattern"] == "flood"]
    assert len(flood) == 1 and flood[0]["n_accounts"] == 20 and flood[0]["features"]["flood_point"] == point["id"]
    assert flood[0]["features"]["flood_share"] == 1.0


def test_a_line_real_viewers_repeat_over_days_is_a_point_but_not_a_flood():
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.meme_quote(8))
    result = find_groups(t["video"], t["comments"], t["accounts"], {})
    point = next(p for p in result["points"] if p["kind"] == "phrase")
    assert point["n_accounts"] == 8 and not point["flood"] and point["why"] == []
    assert not [g for g in result["groups"] if g["pattern"] == "flood"]


def test_a_slogan_only_new_accounts_repeat_is_a_flood_even_when_spread_out():
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.young_phrase_flood(12))
    point = find_groups(t["video"], t["comments"], t["accounts"], {})["points"][0]
    assert point["kind"] == "phrase" and point["flood"] and point["young_share"] == 1.0 and point["timing"] is None
    assert "under 180 days old" in point["why"][0]


def first_rush(n: int, created_days_ago: list[int]) -> tuple[list[dict], dict[str, dict]]:
    """n accounts writing "First!" within three minutes of each other, an hour after the upload."""
    start = synthetic.T0 + dt.timedelta(hours=1)
    comments, accounts = [], {}
    for i in range(n):
        aid = f"UC_rush_{i}"
        accounts[aid] = {"id": aid, "created_at": (synthetic.T0 - dt.timedelta(days=created_days_ago[i])).isoformat(),
                         "subscriber_count": 3, "video_count": 0, "view_count": 0, "country": None}
        comments.append({"id": f"rush{i}", "thread_id": f"rush{i}", "parent_id": None, "author_id": aid, "author_name": "x",
                         "text": ["First!", "first 🔥", "FIRST", "first one here"][i % 4],
                         "published_at": (start + dt.timedelta(seconds=10 * i)).isoformat(), "like_count": 0})
    return comments, accounts


def test_fans_racing_to_write_first_is_not_a_flood():
    days = [400 + 300 * i for i in range(15)]  # long-time viewers, created years apart
    t = synthetic.thread(synthetic.organic_thread(300), first_rush(15, days))
    result = find_groups(t["video"], t["comments"], t["accounts"], {})
    assert not [p for p in result["points"] if p["flood"]]
    assert not [g for g in result["groups"] if g["pattern"] == "flood"]


def test_accounts_created_together_writing_first_is_still_a_flood():
    days = [301] * 15  # one batch of accounts, all made the same day
    t = synthetic.thread(synthetic.organic_thread(300), first_rush(15, days))
    result = find_groups(t["video"], t["comments"], t["accounts"], {})
    assert [g for g in result["groups"] if g["pattern"] == "flood" and g["n_accounts"] == 15]


def test_an_organic_section_has_no_flood():
    t = synthetic.thread(synthetic.organic_thread(300))
    assert not [p for p in find_groups(t["video"], t["comments"], t["accounts"], {})["points"] if p["flood"]]


SIDES_WITH_RELATIONS = [{"id": "S1", "label": "It is corrupt", "relation": "against_video"},
                        {"id": "S2", "label": "It is fine", "relation": "with_video"},
                        {"id": "S3", "label": "The other country lost more", "relation": "elsewhere"}]


def test_alignment_says_how_the_comments_stand_to_the_video():
    """New accounts (all labelled) mock the video and push another subject; a sample of established ones agree."""
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.steering_wave(15))
    wave = [c for c in t["comments"] if c["id"].startswith("wave")]
    sampled = [c for c in t["comments"] if c["id"].startswith("org")][::10]
    stances = {c["id"]: "S3" for c in wave} | {c["id"]: "S2" for c in sampled}
    attitudes = {c["id"]: "mock" for c in wave} | {c["id"]: "agree" for c in sampled}
    result = find_groups(t["video"], t["comments"], t["accounts"], {}, stances, SIDES_WITH_RELATIONS, None, attitudes)
    a = result["alignment"]
    rel = {r["relation"]: r["share"] for r in a["relations"]}
    assert rel["with_video"] == round(300 / 315, 3) and rel["elsewhere"] == round(15 / 315, 3) and rel["against_video"] == 0.0
    att = {r["attitude"]: r["share"] for r in a["attitude"]["rows"]}
    assert att["mock"] == round(15 / 315, 3) and att["agree"] == round(300 / 315, 3)
    assert a["pivot_share"] == round(15 / 315, 3)


def test_points_take_the_side_of_their_labelled_comments():
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.young_phrase_flood(12))
    stances = {c["id"]: "S3" for c in t["comments"] if c["id"].startswith("slogan")}
    point = find_groups(t["video"], t["comments"], t["accounts"], {}, stances, SIDES_WITH_RELATIONS)["points"][0]
    assert point["stance"] == "S3" and point["relation"] == "elsewhere" and point["stance_labelled"] == 12


def test_old_briefs_without_relations_still_work():
    t = synthetic.thread(synthetic.organic_thread(300), synthetic.steering_wave(15))
    result = find_groups(t["video"], t["comments"], t["accounts"], {}, corrupt_stances(t["comments"]), SIDES)
    assert result["alignment"] is None and result["stance"]["pushed"] == ["S1"]


def test_many_people_answering_one_account_is_not_a_flood():
    """A heated reply thread: 12 people answer @Truth101-o3b within 10 minutes, each in their own words."""
    comments, accounts = synthetic.organic_thread(300)
    top = comments[0]
    for i in range(12):
        aid = f"UC_reply_{i}"
        accounts[aid] = {"id": aid, "created_at": "2015-01-01T00:00:00Z", "subscriber_count": 3, "video_count": 0,
                         "view_count": 0, "country": None}
        comments.append({"id": f"rep{i}", "thread_id": top["id"], "parent_id": top["id"], "author_id": aid, "author_name": "x",
                         "text": f"@Truth101-o3b " + " ".join(synthetic.VOCAB[i * 5:i * 5 + 8]),
                         "published_at": f"2026-11-01T20:{i:02d}:00Z", "like_count": 0})
    points = find_groups(synthetic.VIDEO, comments, accounts, {})["points"]
    assert not [p for p in points if p["flood"]]
