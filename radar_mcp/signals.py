"""Finds coordinated groups: accounts in one comment section that act together.

Pure functions over the fetched data, no network and no model calls, so they're cheap to test and tune.

    1. Link two accounts when there is direct evidence they act together:
         similar_text  their comments are near-copies (character n-gram cosine >= TEXT_SIMILARITY)
         reply_chain   young accounts replying in one thread within REPLY_WINDOW, in a stretch of replies with
                       more young accounts than chance allows (binomial test against the section's young-comment
                       rate, p < REPLY_P_VALUE)
    2. Accounts joined by links form a candidate group (connected components, at least MIN_GROUP accounts).
    3. Opinion steering, when comments carry stance labels (which side of the video's subject they take):
       one stance per account, new accounts against established ones. A stance new accounts take far more
       often (Fisher's exact test, Bonferroni-corrected p < STANCE_P_VALUE, at least MIN_STANCE_LIFT times as
       often) is "pushed". New accounts pushing it, outside other groups, that also act together (created within
       STEER_CREATED_WINDOW of each other, or first posting within STEER_POST_WINDOW) form a steering group.
    4. Talking points: what many accounts say alike, over every comment (not only the labelled ones). Either
       nearly the same words (character n-gram cosine >= POINT_SIMILARITY), or the same word: a name, app, coin
       or slogan that many accounts use in a far tighter stretch of time than the section comments in
       (binomial test, Bonferroni-corrected p < FLOOD_P_VALUE). A talking point is "flooded" when its accounts
       are far younger than the section's or bunch far tighter in time; flooded points become flood groups.
       With stance labels, each point gets the side it takes and how that side stands to the video's message.
    5. Each group gets features and a score from `score_group`.

`score_group` is a hand-weighted baseline. It is the seam for a trained model: keep its input
(the features dict) and output (score from 0 to 1, plus the signals that drove it) and the rest
of the system won't notice the change.

Accounts are reported by a masked id (acct_1a2b3c), never by name: the radar reports groups, not people.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict

import numpy as np
from scipy.stats import binom, fisher_exact
from sklearn.feature_extraction.text import TfidfVectorizer

TEXT_SIMILARITY = 0.80  # near-copies score above this; ordinary comments on one topic rarely do
MIN_TEXT_CHARS = 20  # "nice video" is identical across thousands of real people
REPLY_WINDOW = dt.timedelta(minutes=60)
# A busy thread of real viewers holds young accounts at the section's usual rate: a 500-reply thread at 4%
# has about 20. Linking all of them would make a group of strangers. Only a stretch of consecutive replies
# with more young accounts than chance allows is linked. Many stretches are tested, hence the strict p.
REPLY_P_VALUE = 0.001
MIN_YOUNG_RATE = 0.01  # floor for the section's rate, so one young account in a young-free section isn't "impossible"
YOUNG_DAYS = 180  # an account this new when it commented
CREATED_WINDOW_DAYS = 14
BURST_WINDOW = dt.timedelta(minutes=60)
MIN_GROUP = 3
MAX_GROUPS = 10
STANCE_P_VALUE = 0.01
MIN_STANCE_LIFT = 1.5
# A pushed side shows a lean among new accounts; a steering group needs more: accounts that act together.
STEER_CREATED_WINDOW = dt.timedelta(days=1)
STEER_POST_WINDOW = dt.timedelta(minutes=15)
# Stance labels besides the video's sides (S1, S2, ...). Only sides and off_topic are tested for steering:
# neutral isn't a position, and promotion is what the reply-chain and near-copy signals already catch.
OTHER_STANCES = ("off_topic", "promotion", "neutral")
TESTED_OTHER = ("off_topic",)
# What a comment does, besides its side: the Labeler gives each labelled comment one kind (agent/schemas.KINDS).
KINDS = ("question", "request", "complaint", "praise", "joke", "other")
# How a comment treats the video's message, whatever its side (agent/schemas.ATTITUDES).
ATTITUDES = ("agree", "disagree", "mock", "none")
# How a side stands to the video's message (agent/schemas.Relation). off_topic and promotion count as elsewhere.
RELATIONS = ("with_video", "against_video", "elsewhere")
# Talking points. Calibrated on cached sections: at 0.65 one line written a few ways ("flying cars before GTA 6",
# "Stand with Ukraine") is one point; real crowds repeat such lines too, so repetition alone is never a flood.
POINT_SIMILARITY = 0.65
MIN_POINT_ACCOUNTS = 5
TERM = re.compile(r"[^\W_][\w'’]{3,}")  # a word of at least 4 letters or digits
MENTION = re.compile(r"@[\w.\-]+")
FLOOD_WINDOWS = tuple(dt.timedelta(minutes=m) for m in (5, 15, 60))
# Many terms and windows are tested per section, hence the strict p. A flood also needs the point's accounts to
# bunch at least MIN_FLOOD_LIFT times tighter than the section: a huge section makes tiny differences "significant".
FLOOD_P_VALUE = 1e-4
MIN_FLOOD_LIFT = 5.0
# Short chatter ("first", "early", "under 1 min", "100 million ❤") bunches whenever fans race to a new upload. On the
# group eval (evals/groups/flood.py, 39 labelled flood groups) every coordinated flood had a median comment of 61+
# characters, and every flood of 30 or fewer was fans. So a burst of short comments is a flood only when its
# accounts were also created together (CHATTER_TOGETHER of them within CREATED_WINDOW_DAYS), or pass the young test.
CHATTER_CHARS = 40
CHATTER_TOGETHER = 0.8
MAX_POINTS = 8

# The baseline score: each feature is a share from 0 to 1, weighted by how much it says on its own.
WEIGHTS = {
    "text_similarity": 0.30,
    "burst": 0.20,
    "young_share": 0.20,
    "created_cluster": 0.15,
    "same_thread_share": 0.10,
    "sentiment_uniformity": 0.05,
    "stance_push": 0.25,
}


def mask(author_id: str) -> str:
    return "acct_" + hashlib.sha256(author_id.encode()).hexdigest()[:6]


def parse_time(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def normalize(text: str) -> str:
    text = re.sub(r"https?://\S+", " URL ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


class _Groups:
    """Union-find over account ids."""

    def __init__(self):
        self.parent: dict[str, str] = {}

    def find(self, a: str) -> str:
        self.parent.setdefault(a, a)
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def join(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)

    def components(self) -> list[set[str]]:
        out: dict[str, set[str]] = defaultdict(set)
        for a in self.parent:
            out[self.find(a)].add(a)
        return list(out.values())


def is_young(account: dict | None, at: dt.datetime | None) -> bool:
    created = parse_time((account or {}).get("created_at"))
    return bool(created and at and (at - created).days <= YOUNG_DAYS)


def densest_share(times: list[dt.datetime], window: dt.timedelta) -> float:
    """The largest share of these times that fall inside one window."""
    if not times:
        return 0.0
    ts = sorted(times)
    best, j = 0, 0
    for i in range(len(ts)):
        while ts[i] - ts[j] > window:
            j += 1
        best = max(best, i - j + 1)
    return best / len(ts)


def score_group(features: dict) -> tuple[float, list[dict]]:
    """Score from 0 to 1, and every signal with its contribution, largest first."""
    signals = [{"name": k, "value": round(features.get(k, 0.0), 3),
                "contribution": round(w * features.get(k, 0.0), 3)} for k, w in WEIGHTS.items()]
    signals.sort(key=lambda s: s["contribution"], reverse=True)
    return round(min(1.0, sum(s["contribution"] for s in signals)), 3), signals


def describe(signal: dict, features: dict) -> str:
    v = signal["value"]
    return {
        "text_similarity": f"their comments are {v:.0%} alike on average",
        "burst": f"{v:.0%} of their comments were posted within one hour",
        "young_share": f"{v:.0%} of the accounts were under {YOUNG_DAYS} days old when they commented",
        "created_cluster": f"{v:.0%} of the accounts were created within the same {CREATED_WINDOW_DAYS} days",
        "same_thread_share": f"{v:.0%} of their comments are in one reply thread",
        "sentiment_uniformity": f"{v:.0%} of their comments share one sentiment ({features.get('main_sentiment')})",
        "stance_push": f"{v:.0%} of their labelled comments take a side that new accounts push here",
    }[signal["name"]]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a share k/n."""
    if not n:
        return 0.0, 0.0
    p = k / n
    centre, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)


def stance_comparison(comments: list[dict], accounts: dict[str, dict], stances: dict[str, str],
                      sides: list[dict]) -> dict:
    """Which side new accounts take, against established accounts. The unit is the account: each gets the
    stance most of its labelled comments take. New accounts are labelled in full; established accounts are a
    random sample, so their shares carry a confidence interval.

    Each row's "overall" share estimates the split among every commenter: the new and the established shares,
    weighted by how many commenters of each kind the thread has. A plain count of labelled accounts would
    over-count new accounts, which are all labelled while established ones are sampled."""
    times = {c["id"]: parse_time(c.get("published_at")) for c in comments}
    first_seen: dict[str, dt.datetime | None] = {}
    by_author: dict[str, list[dict]] = defaultdict(list)
    for c in comments:
        a, t = c["author_id"], times[c["id"]]
        if first_seen.get(a) is None or (t and t < first_seen[a]):
            first_seen[a] = t
        if c["id"] in stances:
            by_author[c["author_id"]].append(c)
    stance_of, young = {}, {}
    for a, cs in by_author.items():
        stance_of[a] = Counter(stances[c["id"]] for c in cs).most_common(1)[0][0]
        first = min((times[c["id"]] for c in cs if times[c["id"]]), default=None)
        young[a] = is_young(accounts.get(a), first)
    new = [a for a in stance_of if young[a]]
    old = [a for a in stance_of if not young[a]]
    # Every commenter, labelled or not: the weights of the overall split.
    all_new = sum(is_young(accounts.get(a), t) for a, t in first_seen.items())
    strata = [(n, group) for n, group in ((all_new, new), (len(first_seen) - all_new, old)) if group]
    covered = sum(n for n, _ in strata)
    keys = [s["id"] for s in sides] + list(OTHER_STANCES)
    tested = [s["id"] for s in sides] + list(TESTED_OTHER)
    rows = []
    for key in keys:
        k1, k0 = sum(stance_of[a] == key for a in new), sum(stance_of[a] == key for a in old)
        n1, n0 = len(new), len(old)
        row = {"stance": key, "label": next((s["label"] for s in sides if s["id"] == key), key.replace("_", " ")),
               "new": {"accounts": k1, "of": n1, "share": round(k1 / n1, 3) if n1 else 0.0, "ci": wilson(k1, n1)},
               "established": {"accounts": k0, "of": n0, "share": round(k0 / n0, 3) if n0 else 0.0, "ci": wilson(k0, n0)},
               "overall": {"share": round(sum(n * sum(stance_of[a] == key for a in group) / len(group)
                                               for n, group in strata) / covered, 3) if covered else 0.0},
               "tested": key in tested, "lift": None, "p_value": None, "pushed": False}
        if key in tested and n1 and n0:
            p1, p0 = k1 / n1, k0 / n0
            row["lift"] = round(p1 / p0, 2) if p0 else None
            p = fisher_exact([[k1, n1 - k1], [k0, n0 - k0]], alternative="greater")[1]
            row["p_value"] = float(min(1.0, p * len(tested)))  # Bonferroni over the stances tested
            row["pushed"] = bool(row["p_value"] < STANCE_P_VALUE and k1 >= MIN_GROUP
                                 and (p0 == 0 or p1 / p0 >= MIN_STANCE_LIFT))
        rows.append(row)
    return {"unit": "accounts", "new_accounts": len(new), "established_accounts": len(old), "rows": rows,
            "commenters": len(first_seen),
            "pushed": [r["stance"] for r in rows if r["pushed"]], "young_days": YOUNG_DAYS,
            "p_threshold": STANCE_P_VALUE, "min_lift": MIN_STANCE_LIFT,
            "_pushers": {r["stance"]: [a for a in new if stance_of[a] == r["stance"]] for r in rows if r["pushed"]}}


def comment_split(comments: list[dict], accounts: dict[str, dict], labels: dict[str, str], keys: tuple[str, ...],
                  name: str) -> dict:
    """Estimated shares of all comments per label. The unit is the comment. New accounts' comments are labelled in
    full and the rest sampled, so each label's share is the two groups' shares weighted by how many comments each
    wrote. Each row is {name: label, "labelled": count, "share": estimate}."""
    strata = {True: [0, Counter(), 0], False: [0, Counter(), 0]}  # young comment? -> [comments, labels, labelled]
    for c in comments:
        s = strata[is_young(accounts.get(c["author_id"]), parse_time(c.get("published_at")))]
        s[0] += 1
        if labels.get(c["id"]) in keys:
            s[1][labels[c["id"]]] += 1
            s[2] += 1
    covered = sum(n for n, _, labelled in strata.values() if labelled)
    rows = [{name: k, "labelled": sum(cnt[k] for _, cnt, _ in strata.values()),
             "share": round(sum(n * cnt[k] / labelled for n, cnt, labelled in strata.values() if labelled) / covered, 3)
             if covered else 0.0} for k in keys]
    return {"unit": "comments", "comments": len(comments), "labelled": sum(s[2] for s in strata.values()), "rows": rows}


def kind_split(comments: list[dict], accounts: dict[str, dict], kinds: dict[str, str]) -> dict:
    """What comments do (ask, request, complain, praise, joke), as estimated shares of all comments."""
    return comment_split(comments, accounts, kinds, KINDS, "kind")


def relation_of(stance: str | None, sides: list[dict]) -> str | None:
    """How a stance stands to the video's message: a side's relation, elsewhere for off_topic and promotion,
    none for neutral. None when unknown (no stance, or a brief from before sides had relations)."""
    if stance in ("off_topic", "promotion"):
        return "elsewhere"
    if stance == "neutral":
        return "none"
    rel = next((s.get("relation") for s in sides if s.get("id") == stance), None)
    return rel if rel in RELATIONS else None


def video_alignment(comments: list[dict], accounts: dict[str, dict], stance: dict | None, sides: list[dict],
                    stances: dict[str, str], attitudes: dict[str, str]) -> dict | None:
    """Does the section follow the video? Three estimates over every commenter or comment:
    relations: commenters (each once, from the stance split) whose side goes with the video's message, against it,
        elsewhere (another question, off topic, promotion) or nowhere (neutral). None if the sides have no relations.
    attitude: comments that agree with the message, disagree, mock it, or don't engage it.
    pivot_share: comments that reject or mock the message while pushing something else: "not A, look at B"."""
    relations = None
    if stance and sides and all(s.get("relation") in RELATIONS for s in sides):
        shares: Counter = Counter()
        members: dict[str, list[str]] = defaultdict(list)
        for row in stance["rows"]:
            rel = relation_of(row["stance"], sides) or "none"
            shares[rel] += row["overall"]["share"]
            members[rel].append(row["stance"])
        relations = [{"relation": r, "share": round(shares[r], 3), "stances": members[r]} for r in RELATIONS + ("none",)]
    attitude = comment_split(comments, accounts, attitudes, ATTITUDES, "attitude") if attitudes else None
    pivot = None
    both = {cid: a for cid, a in attitudes.items() if cid in stances}
    if both and relations:
        labels = {cid: "pivot" if a in ("disagree", "mock") and relation_of(stances[cid], sides) == "elsewhere" else "other"
                  for cid, a in both.items()}
        pivot = comment_split(comments, accounts, labels, ("pivot", "other"), "label")["rows"][0]["share"]
    if relations is None and attitude is None:
        return None
    return {"relations": relations, "attitude": attitude, "pivot_share": pivot}


def _bunching(first_uses: list[dt.datetime], section: list[dt.datetime]) -> dict | None:
    """The window (of FLOOD_WINDOWS) where these accounts bunch most against the section: k of the n accounts
    first used the point inside it, while the section wrote a share p0 of its comments there. The p-value is
    P(at least k of n | each lands there with p0), not yet corrected. None if no window has MIN_POINT_ACCOUNTS
    accounts bunched MIN_FLOOD_LIFT times tighter than the section."""
    ts, n, total, best = sorted(first_uses), len(first_uses), len(section), None
    for w in FLOOD_WINDOWS:
        j = 0
        for i in range(n):
            while ts[i] - ts[j] > w:
                j += 1
            k = i - j + 1
            if k < MIN_POINT_ACCOUNTS:
                continue
            p0 = max(1, bisect_right(section, ts[j] + w) - bisect_left(section, ts[j])) / total
            if k / n / p0 < MIN_FLOOD_LIFT:
                continue
            p = float(binom.sf(k - 1, n, p0))
            if best is None or p < best["p"]:
                best = {"p": p, "accounts": k, "of": n, "window_minutes": int(w.total_seconds() // 60),
                        "section_share": round(p0, 4), "start": ts[j]}
    return best


def _chatter(texts: list[str]) -> bool:
    """Short comments: the median, without @handles, is at most CHATTER_CHARS characters."""
    lengths = sorted(len(MENTION.sub(" ", t).strip()) for t in texts)
    return bool(lengths) and lengths[len(lengths) // 2] <= CHATTER_CHARS


def _created_together(first: dict[str, dt.datetime], accounts: dict[str, dict]) -> bool:
    """At least CHATTER_TOGETHER of these accounts were created within CREATED_WINDOW_DAYS of each other."""
    created = [d for d in (parse_time((accounts.get(a) or {}).get("created_at")) for a in first) if d]
    window = dt.timedelta(days=CREATED_WINDOW_DAYS)
    return bool(first) and densest_share(created, window) * len(created) / len(first) >= CHATTER_TOGETHER


def talking_points(comments: list[dict],accounts: dict[str, dict], times: dict, S=None, rows: list[str] | None = None) -> list[dict]:
    """What many accounts say alike, flooded or not. comments: the section without the creator. S: the cosine
    matrix (sparse) of the long comments, whose ids are rows. Returns points without ids, floods first."""
    section = sorted(t for t in times.values() if t)
    by_id = {c["id"]: c for c in comments}
    n_accounts = len({c["author_id"] for c in comments})
    first_seen: dict[str, dt.datetime] = {}
    for c in comments:
        t = times[c["id"]]
        if t and (c["author_id"] not in first_seen or t < first_seen[c["author_id"]]):
            first_seen[c["author_id"]] = t
    young_rate = max(MIN_YOUNG_RATE, sum(is_young(accounts.get(a), t) for a, t in first_seen.items()) / max(1, n_accounts))

    def first_uses(ids) -> dict[str, dt.datetime]:
        out: dict[str, dt.datetime] = {}
        for cid in ids:
            c, t = by_id[cid], times[cid]
            if t and (c["author_id"] not in out or t < out[c["author_id"]]):
                out[c["author_id"]] = t
        return out

    # Same words: comments linked at POINT_SIMILARITY, written by enough different accounts.
    phrases = []
    if S is not None and rows:
        alike = _Groups()
        for r, c, v in zip(S.row, S.col, S.data):
            if r < c and v >= POINT_SIMILARITY:
                alike.join(rows[r], rows[c])
        for ids in alike.components():
            if len({by_id[cid]["author_id"] for cid in ids}) >= MIN_POINT_ACCOUNTS:
                phrases.append({"kind": "phrase", "terms": [], "ids": set(ids)})

    # The same word: terms enough accounts use, bunched far tighter than the section. Each account counts once.
    uses: dict[str, dict[str, dt.datetime]] = defaultdict(dict)
    term_ids: dict[str, list[str]] = defaultdict(list)
    capitals: Counter = Counter()  # comments that write the term with a capital: names, apps, coins
    forms: dict[str, Counter] = defaultdict(Counter)  # how the term is written, to show it as people write it
    for c in sorted(comments, key=lambda c: c.get("published_at") or ""):
        if not times[c["id"]]:
            continue
        words = {}
        # An @handle is who a reply answers: many people answering one person in a heated thread is not a flood.
        for raw in TERM.findall(MENTION.sub(" ", c["text"])):
            words[raw.lower()] = words.get(raw.lower(), False) or raw[0].isupper()
            forms[raw.lower()][raw] += 1
        for w, capital in words.items():
            if not w.isdigit():
                uses[w].setdefault(c["author_id"], times[c["id"]])
                term_ids[w].append(c["id"])
                capitals[w] += capital
    candidates = {w: u for w, u in uses.items() if len(u) >= MIN_POINT_ACCOUNTS}
    term_tests = len(candidates) * len(FLOOD_WINDOWS)
    terms = []
    for w, u in candidates.items():
        b = _bunching(list(u.values()), section)
        if b and b["p"] * term_tests < FLOOD_P_VALUE:
            end = b["start"] + dt.timedelta(minutes=b["window_minutes"])
            inside = {a for a, t in u.items() if b["start"] <= t <= end}
            terms.append({"kind": "term", "terms": [w], "ids": {cid for cid in term_ids[w] if by_id[cid]["author_id"] in inside},
                          "timing": {**b, "p": min(1.0, b["p"] * term_tests), "term": forms[w].most_common(1)[0][0]}})
    # One flood shows up as several words ("who joined X today"): merge terms that share most accounts, then
    # fold a term into a same-words point that holds most of its accounts.
    # Strongest first; on a tie, the one most often written as a name, so a point is named "Zorvex", not "live".
    terms.sort(key=lambda t: (t["timing"]["p"], -capitals[t["terms"][0]] / len(term_ids[t["terms"][0]])))
    merged: list[dict] = []
    for t in terms:
        mine = {by_id[cid]["author_id"] for cid in t["ids"]}
        home = next((m for m in merged + phrases
                     if len(mine & {by_id[cid]["author_id"] for cid in m["ids"]}) >= 0.5 * len(mine)), None)
        if home is None:
            merged.append(t)
        else:
            home["terms"].append(t["terms"][0])
            home["ids"] |= t["ids"] if home["kind"] == "term" else set()
            home.setdefault("timing", t["timing"])

    points = []
    phrase_tests = max(1, len(phrases)) * (1 + len(FLOOD_WINDOWS))
    for p in phrases + merged:
        ids = sorted(p["ids"], key=lambda cid: by_id[cid].get("published_at") or "")
        first = first_uses(ids)
        n = len(first)
        young = sum(is_young(accounts.get(a), t) for a, t in first.items())
        why, flood = [], False
        timing = p.get("timing")
        if p["kind"] == "phrase" and timing is None:
            b = _bunching(list(first.values()), section)
            if b and b["p"] * phrase_tests < FLOOD_P_VALUE:
                timing = {**b, "p": min(1.0, b["p"] * phrase_tests)}
        if timing and _chatter([by_id[cid]["text"] for cid in ids]) and not _created_together(first, accounts):
            timing = None  # fans racing to a new upload, not a campaign; the young test below still applies
        if timing:
            flood = True
            who =(f"{timing['accounts']} of the {timing['of']} accounts that wrote “{timing['term']}” first wrote it"
                   if timing.get("term") else f"{timing['accounts']} of the {timing['of']} accounts first said it")
            why.append(f"{who} within {timing['window_minutes']} minutes, when the whole section wrote "
                       f"{timing['section_share']:.1%} of its comments")
        p_young = float(binom.sf(young - 1, n, young_rate)) * phrase_tests if young else 1.0
        if young >= MIN_POINT_ACCOUNTS and p_young < FLOOD_P_VALUE:
            flood = True
            why.append(f"{young} of the {n} accounts were under {YOUNG_DAYS} days old, against {young_rate:.0%} of all commenters")
        ts = [times[cid] for cid in ids if times[cid]]
        points.append({
            "kind": p["kind"], "terms": [forms[w].most_common(1)[0][0] for w in p["terms"]], "comment_ids": ids, "n_accounts": n, "n_comments": len(ids),
            "example": by_id[ids[0]]["text"][:300], "first_at": by_id[ids[0]].get("published_at"),
            "span_minutes": round((max(ts) - min(ts)).total_seconds() / 60, 1) if ts else None,
            "young_share": round(young / n, 3) if n else 0.0, "section_young_share": round(young_rate, 3),
            "no_upload_share": round(sum(1 for a in first if (accounts.get(a) or {}).get("video_count") == 0) / n, 3) if n else 0.0,
            "timing": {k: v for k, v in timing.items() if k != "start"} if timing else None,
            "p_young": round(min(1.0, p_young), 6), "flood": flood, "why": why,
        })
    points.sort(key=lambda p: (not p["flood"], -p["n_accounts"]))
    return points[:MAX_POINTS]


def find_groups(video: dict, comments: list[dict], accounts: dict[str, dict], sentiments: dict[str, str],
                stances: dict[str, str] | None = None, sides: list[dict] | None = None,
                comment_kinds: dict[str, str] | None = None, attitudes: dict[str, str] | None = None) -> dict:
    """Candidate groups, talking points, the thread's baseline rates, a timeline and sentiment by group membership.

    video: fetch_video's dict. comments: fetch_comments' dicts. accounts: channel id -> fetch_channels' dict.
    sentiments: comment id -> label. stances: comment id -> stance label (S1.., off_topic, promotion, neutral),
    for the comments that were labelled; sides: the video's sides, [{"id": "S1", "label": ...}].
    comment_kinds: comment id -> question, request, complaint, praise, joke or other, for the same comments.
    attitudes: comment id -> agree, disagree, mock or none (toward the video's message), for the same comments.
    """
    stances = stances or {}
    attitudes = attitudes or {}
    sides = sides or []
    creator = video.get("channel_id")
    comments = [c for c in comments if c.get("author_id") and c["author_id"] != creator]
    times = {c["id"]: parse_time(c.get("published_at")) for c in comments}
    links = _Groups()
    edge_kinds: dict[frozenset, Counter] = defaultdict(Counter)

    def link(a: str, b: str, kind: str) -> None:
        if a != b:
            links.join(a, b)
            edge_kinds[frozenset((a, b))][kind] += 1

    # 1a. Near-copies by different accounts
    texts = [normalize(c["text"]) for c in comments]
    long_ix = [i for i, t in enumerate(texts) if len(t) >= MIN_TEXT_CHARS]
    sim_of: dict[str, int] = {}  # comment id -> row in X
    X = S = None
    if len(long_ix) >= 2:
        X = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True).fit_transform(
            [texts[i] for i in long_ix])
        sim_of = {comments[i]["id"]: row for row, i in enumerate(long_ix)}
        S = (X @ X.T).tocoo()
        for r, c, v in zip(S.row, S.col, S.data):
            if r < c and v >= TEXT_SIMILARITY:
                link(comments[long_ix[r]]["author_id"], comments[long_ix[c]]["author_id"], "similar_text")

    # 1b. Young accounts crowding one reply thread
    young_of = {c["id"]: is_young(accounts.get(c["author_id"]), times[c["id"]]) for c in comments}
    young_rate = max(MIN_YOUNG_RATE, sum(young_of.values()) / len(comments)) if comments else MIN_YOUNG_RATE
    by_thread: dict[str, list[dict]] = defaultdict(list)
    for c in comments:
        if times[c["id"]]:
            by_thread[c["thread_id"]].append(c)
    for thread in by_thread.values():
        thread.sort(key=lambda c: times[c["id"]])
        young = [i for i, c in enumerate(thread) if young_of[c["id"]]]  # positions in the thread
        for x, i in enumerate(young):
            for y in range(x + 1, len(young)):
                j = young[y]
                if times[thread[j]["id"]] - times[thread[i]["id"]] > REPLY_WINDOW:
                    break
                # The stretch from reply i to reply j: j - i + 1 comments, y - x + 1 of them young.
                # P(at least that many young, if each comment is young at the section's rate)
                if binom.sf(y - x, j - i + 1, young_rate) < REPLY_P_VALUE:
                    for k in young[x + 1:y + 1]:
                        link(thread[i]["author_id"], thread[k]["author_id"], "reply_chain")

    # 3. Stances new accounts push
    stance = stance_comparison(comments, accounts, stances, sides) if stances else None
    pushed = set(stance["pushed"]) if stance else set()

    # 4. Talking points, with the side each takes (from its labelled comments) and how that side stands to the video
    points = talking_points(comments, accounts, times, S, [comments[i]["id"] for i in long_ix] if S is not None else None)
    for i, p in enumerate(points, 1):
        p["id"] = f"P{i}"
        said = Counter(stances[cid] for cid in p["comment_ids"] if cid in stances)
        p["stance"] = said.most_common(1)[0][0] if said else None
        p["stance_labelled"] = sum(said.values())
        p["relation"] = relation_of(p["stance"], sides)
        felt = Counter(attitudes[cid] for cid in p["comment_ids"] if cid in attitudes)
        p["attitude"] = felt.most_common(1)[0][0] if felt else None
    flooded = {cid for p in points if p["flood"] for cid in p["comment_ids"]}

    # 2-4. Groups and their features
    by_author: dict[str, list[dict]] = defaultdict(list)
    for c in comments:
        by_author[c["author_id"]].append(c)
    components = [(m, None) for m in links.components() if len(m) >= MIN_GROUP]
    linked = {a for m, _ in components for a in m}
    for key, pushers in (stance or {}).get("_pushers", {}).items():
        free = [a for a in pushers if a not in linked]
        first_post = {a: min((times[c["id"]] for c in comments if c["author_id"] == a and stances.get(c["id"]) == key
                              and times[c["id"]]), default=None) for a in free}
        created = {a: parse_time((accounts.get(a) or {}).get("created_at")) for a in free}
        together = _Groups()
        for i, a in enumerate(free):
            together.find(a)
            for b in free[i + 1:]:
                if ((created[a] and created[b] and abs(created[a] - created[b]) <= STEER_CREATED_WINDOW) or
                        (first_post[a] and first_post[b] and abs(first_post[a] - first_post[b]) <= STEER_POST_WINDOW)):
                    together.join(a, b)
        components += [(members, ("steering", key)) for members in together.components() if len(members) >= MIN_GROUP]
    # Flooded talking points: their accounts that no other group holds are a flood group, with only these comments.
    taken = {a for m, _ in components for a in m}
    for p in points:
        if p["flood"]:
            free = {c["author_id"] for c in comments if c["id"] in set(p["comment_ids"])} - taken
            if len(free) >= MIN_GROUP:
                components.append((free, ("flood", p["id"])))
                taken |= free
    groups = []
    for members, why in components:
        kind, key = why or (None, None)
        steering = key if kind == "steering" else None
        point = next((p for p in points if p["id"] == key), None) if kind == "flood" else None
        cs = sorted((c for m in members for c in by_author[m]
                     if (not steering or stances.get(c["id"]) == steering) and (not point or c["id"] in set(point["comment_ids"]))),
                    key=lambda c: c.get("published_at") or "")
        ts = [times[c["id"]] for c in cs if times[c["id"]]]
        accs = [accounts.get(m) for m in members]

        rows = [sim_of[c["id"]] for c in cs if c["id"] in sim_of]
        authors_of_rows = [c["author_id"] for c in cs if c["id"] in sim_of]
        text_similarity = 0.0
        if X is not None and len(rows) >= 2:
            sub = (X[rows] @ X[rows].T).toarray()
            different = np.array([[a != b for b in authors_of_rows] for a in authors_of_rows])
            if different.any():
                text_similarity = float(sub[different].mean())

        first_comment = {m: min((times[c["id"]] for c in by_author[m] if times[c["id"]]), default=None) for m in members}
        created = sorted(d for d in (parse_time((a or {}).get("created_at")) for a in accs) if d)
        created_cluster = densest_share(created, dt.timedelta(days=CREATED_WINDOW_DAYS)) * len(created) / len(members)
        labels = [sentiments.get(c["id"]) for c in cs if sentiments.get(c["id"])]
        labelled = [c for c in cs if c["id"] in stances]
        main_sentiment, main_count = Counter(labels).most_common(1)[0] if labels else (None, 0)
        kinds = Counter()
        for pair, k in edge_kinds.items():
            if pair <= members:
                kinds.update(k)

        features = {
            "text_similarity": round(text_similarity, 3),
            "burst": round(densest_share(ts, BURST_WINDOW), 3),
            "young_share": round(sum(is_young(accounts.get(m), first_comment[m]) for m in members) / len(members), 3),
            "created_cluster": round(created_cluster, 3),
            "same_thread_share": round(Counter(c["thread_id"] for c in cs).most_common(1)[0][1] / len(cs), 3),
            "sentiment_uniformity": round(main_count / len(labels), 3) if labels else 0.0,
            "stance_push": round(sum(stances.get(c["id"]) in pushed for c in labelled) / len(labelled), 3) if labelled else 0.0,
            "main_sentiment": main_sentiment,
            "steering_stance": steering,
            "flood_point": point["id"] if point else None,
            "flood_share": round(sum(c["id"] in flooded for c in cs) / len(cs), 3),
            "no_upload_share": round(sum(1 for a in accs if a and a.get("video_count") == 0) / len(members), 3),
            "span_minutes": round((max(ts) - min(ts)).total_seconds() / 60, 1) if ts else None,
            "links": dict(kinds),
        }
        score, signals = score_group(features)
        for s in signals:
            s["text"] = describe(s, features)
        pattern = ("steering" if steering else
                   "flood" if point else
                   "reply_chain" if kinds["reply_chain"] > kinds["similar_text"] else
                   "copy_paste" if kinds["similar_text"] else "mixed")
        groups.append({
            "accounts": sorted(mask(m) for m in members),
            "comment_ids": [c["id"] for c in cs],
            "n_accounts": len(members),
            "n_comments": len(cs),
            "first_at": cs[0].get("published_at"),
            "last_at": cs[-1].get("published_at"),
            "pattern": pattern,
            "score": score,
            "features": features,
            "signals": signals,
            "sentiment": distribution_of(labels),
            "stances": dict(Counter(stances[c["id"]] for c in labelled)),
        })
    groups.sort(key=lambda g: (g["score"], g["n_accounts"]), reverse=True)
    # Flood groups are always kept: they come from a test, not only a score.
    groups = groups[:MAX_GROUPS] + [g for g in groups[MAX_GROUPS:] if g["pattern"] == "flood"]
    for i, g in enumerate(groups, 1):
        g["id"] = f"G{i}"

    grouped_ids = {cid for g in groups for cid in g["comment_ids"]}
    all_times = [t for t in times.values() if t]
    authors = list(by_author)
    first_by_author = {a: min((times[c["id"]] for c in by_author[a] if times[c["id"]]), default=None) for a in authors}
    baseline = {
        "comments": len(comments),
        "accounts": len(authors),
        "young_share": round(sum(is_young(accounts.get(a), first_by_author[a]) for a in authors) / len(authors), 3) if authors else 0.0,
        "no_upload_share": round(sum(1 for a in authors if (accounts.get(a) or {}).get("video_count") == 0) / len(authors), 3) if authors else 0.0,
        "densest_hour_share": round(densest_share(all_times, BURST_WINDOW), 3),
        "reply_share": round(sum(1 for c in comments if c.get("parent_id")) / len(comments), 3) if comments else 0.0,
        "grouped_comment_share": round(len(grouped_ids) / len(comments), 3) if comments else 0.0,
    }
    if stance:
        stance.pop("_pushers")
    return {
        "groups": groups,
        "baseline": baseline,
        "stance": stance,
        "kinds": kind_split(comments, accounts, comment_kinds) if comment_kinds else None,
        "points": points,
        "alignment": video_alignment(comments, accounts, stance, sides, stances, attitudes),
        "timeline": timeline(comments, times, groups),
        "sentiment": {
            "all": distribution_of([sentiments.get(c["id"]) for c in comments if sentiments.get(c["id"])]),
            "grouped": distribution_of([sentiments.get(c) for c in grouped_ids if sentiments.get(c)]),
            "organic": distribution_of([sentiments.get(c["id"]) for c in comments
                                        if c["id"] not in grouped_ids and sentiments.get(c["id"])]),
        },
        "settings": {"text_similarity": TEXT_SIMILARITY, "min_text_chars": MIN_TEXT_CHARS,
                     "reply_window_minutes": REPLY_WINDOW.total_seconds() / 60, "reply_p_value": REPLY_P_VALUE, "young_days": YOUNG_DAYS,
                     "created_window_days": CREATED_WINDOW_DAYS, "min_group": MIN_GROUP, "weights": WEIGHTS,
                     "stance_p_value": STANCE_P_VALUE, "min_stance_lift": MIN_STANCE_LIFT,
                     "steer_created_window_hours": STEER_CREATED_WINDOW.total_seconds() / 3600,
                     "steer_post_window_minutes": STEER_POST_WINDOW.total_seconds() / 60,
                     "point_similarity": POINT_SIMILARITY, "min_point_accounts": MIN_POINT_ACCOUNTS,
                     "flood_p_value": FLOOD_P_VALUE, "min_flood_lift": MIN_FLOOD_LIFT,
                     "flood_windows_minutes": [int(w.total_seconds() // 60) for w in FLOOD_WINDOWS]},
    }


def distribution_of(labels: list[str]) -> dict:
    n = len(labels)
    return {lab: (round(labels.count(lab) / n, 3) if n else 0.0) for lab in ("negative", "neutral", "positive")} | {"n": n}


BIN_CHOICES = [5, 15, 60, 180, 360, 1440, 10080]  # minutes
MAX_BINS = 72


def timeline(comments: list[dict], times: dict, groups: list[dict]) -> dict:
    """Comments per time bin, and how many of them came from each group. Bins grow until there are at most MAX_BINS."""
    ts = [t for t in times.values() if t]
    if not ts:
        return {"bin_minutes": 0, "bins": []}
    start, end = min(ts), max(ts)
    span = (end - start).total_seconds() / 60
    size = next((b for b in BIN_CHOICES if span / b <= MAX_BINS), int(span // MAX_BINS) + 1)
    n = int(span // size) + 1
    group_of = {cid: g["id"] for g in groups for cid in g["comment_ids"]}
    bins = [{"start": (start + dt.timedelta(minutes=i * size)).isoformat(), "total": 0, "groups": {}} for i in range(n)]
    for c in comments:
        t = times[c["id"]]
        if not t:
            continue
        b = bins[int((t - start).total_seconds() / 60 // size)]
        b["total"] += 1
        if c["id"] in group_of:
            b["groups"][group_of[c["id"]]] = b["groups"].get(group_of[c["id"]], 0) + 1
    return {"bin_minutes": size, "bins": bins}
