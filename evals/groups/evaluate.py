"""How well find_groups separates coordinated groups from innocent look-alikes, on made-up sections.

    uv run python -m evals.groups.evaluate [n_sections]

Each section mixes organic comments with a random set of coordinated groups (scam ring, copy-paste, steering
wave) and innocent ones (premiere chant, meme quote, newcomer thread), each of random size. The truth comes
from the generator, so no labelling is needed. Free: no network, no model.

Reports, per kind: how often a group was found, its mean score, and how often it reaches MIN_SCORE (would be
sent to the agents). Overall: ROC AUC of the score, coordinated vs innocent.
"""

from __future__ import annotations

import datetime as dt
import random
import sys
from collections import Counter, defaultdict

from sklearn.metrics import roc_auc_score

from radar_mcp import signals
from tests import synthetic as syn

MIN_SCORE = 0.5  # agent/pipeline.py default
COORDINATED = {"UC_scam": "scam_reply_chain", "UC_tpl": "copy_paste", "UC_wave": "steering_wave"}
INNOCENT = {"UC_fan": "premiere_chant", "UC_meme": "meme_quote", "UC_new": "newcomer_thread"}
KINDS = COORDINATED | INNOCENT


def kind_of(author_id: str) -> str | None:
    return next((k for p, k in KINDS.items() if author_id.startswith(p + "_")), None)


def section(seed: int) -> tuple[dict, dict, list]:
    rng = random.Random(seed)
    parts = [syn.organic_thread(n_accounts=rng.randint(40, 120), seed=seed)]
    T = lambda h: syn.T0 + dt.timedelta(hours=h)  # noqa: E731
    hard = rng.random() < 0.5  # half the sections use the harder variants
    hs = seed if hard else None
    makers = {
        "scam_reply_chain": lambda: syn.scam_reply_chain(n=rng.randint(4, 8), start=T(rng.uniform(1, 40)), seed=hs),
        "copy_paste": lambda: syn.copy_paste_group(n=rng.randint(3, 6), start=T(rng.uniform(1, 40)), seed=hs),
        "steering_wave": lambda: syn.steering_wave(n=rng.randint(8, 20), start=T(rng.uniform(1, 40)), seed=seed, spread=hard),
        "premiere_chant": lambda: syn.premiere_chant(n=rng.randint(4, 12), seed=seed, new_fans=0.5 if hard else 0.0),
        "meme_quote": lambda: syn.meme_quote(n=rng.randint(3, 8), seed=seed),
        "newcomer_thread": lambda: syn.newcomer_thread(n=rng.randint(3, 7), start=T(rng.uniform(1, 40)), seed=seed,
                                                       same_week=hard),
    }
    chosen = [k for k in makers if rng.random() < 0.5] or [rng.choice(list(makers))]
    parts += [makers[k]() for k in chosen]
    t = syn.thread(*parts)
    # Stances, as the Labelers would give them: the wave takes S1, everyone else splits.
    stances = {c["id"]: "S1" if c["author_id"].startswith("UC_wave_") else rng.choice(["S1", "S2", "S2", "neutral"])
               for c in t["comments"]}
    sides = [{"id": "S1", "label": "it is corrupt"}, {"id": "S2", "label": "it is fine"}]
    found = signals.find_groups(t["video"], t["comments"], t["accounts"], {}, stances, sides)
    return t, found, chosen


def main(n: int = 300) -> None:
    planted, hit, scores = Counter(), Counter(), defaultdict(list)
    y, s = [], []
    for seed in range(n):
        t, found, chosen = section(seed)
        planted.update(chosen)
        unmask = {signals.mask(a): a for a in t["accounts"]}
        seen = set()
        for g in found["groups"]:
            kinds = Counter(kind_of(unmask[m]) for m in g["accounts"])
            kind, count = kinds.most_common(1)[0]
            if kind is None or count < len(g["accounts"]) / 2:
                kind = "organic_mix"
            scores[kind].append(g["score"])
            if kind in KINDS.values() and kind not in seen:
                seen.add(kind)
                hit[kind] += 1
            if kind != "organic_mix":
                y.append(kind in COORDINATED.values())
                s.append(g["score"])
    print(f"{n} sections, MIN_SCORE {MIN_SCORE}\n")
    print(f"{'kind':18} {'planted':>7} {'found':>6} {'mean score':>10} {'>= MIN_SCORE':>12}")
    for label, group in (("coordinated", COORDINATED), ("innocent", INNOCENT)):
        print(f"-- {label}")
        for kind in group.values():
            sc = scores[kind]
            print(f"{kind:18} {planted[kind]:7} {hit[kind] / max(1, planted[kind]):6.0%} "
                  f"{(sum(sc) / len(sc)) if sc else 0:10.2f} {(sum(x >= MIN_SCORE for x in sc) / len(sc)) if sc else 0:12.0%}")
    if scores["organic_mix"]:
        print(f"{'organic_mix':18} {'':7} {'':6} {sum(scores['organic_mix']) / len(scores['organic_mix']):10.2f}  ({len(scores['organic_mix'])} groups)")
    if len(set(y)) == 2:
        print(f"\nROC AUC, coordinated vs innocent: {roc_auc_score(y, s):.3f}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
