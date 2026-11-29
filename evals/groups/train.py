"""Learn score_group's weights from made-up sections, and compare with the hand weights on unseen sections.

    uv run python -m evals.groups.train [n_train] [n_test]

Training sections use seeds 0..n_train-1, test sections start at seed 100000, so no section is in both.
Prints AUC and, at a threshold, how many coordinated groups are kept and innocent ones sent to the agents.
"""

from __future__ import annotations

import sys
from collections import Counter

from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from evals.groups import evaluate as ev
from radar_mcp import signals

FEATURES = list(signals.WEIGHTS)


def dataset(seeds) -> tuple[list[list[float]], list[bool], list[float]]:
    X, y, hand = [], [], []
    for seed in seeds:
        t, found, _ = ev.section(seed)
        unmask = {signals.mask(a): a for a in t["accounts"]}
        for g in found["groups"]:
            kind, count = Counter(ev.kind_of(unmask[m]) for m in g["accounts"]).most_common(1)[0]
            if kind and count >= len(g["accounts"]) / 2:
                X.append([g["features"][f] for f in FEATURES])
                y.append(kind in ev.COORDINATED.values())
                hand.append(g["score"])
    return X, y, hand


def at(y: list[bool], p: list[float], threshold: float) -> str:
    pos, neg = sum(y), len(y) - sum(y)
    kept = sum(1 for a, b in zip(y, p) if a and b >= threshold) / pos
    sent = sum(1 for a, b in zip(y, p) if not a and b >= threshold) / neg
    return f"at {threshold:.2f}: coordinated kept {kept:4.0%}, innocent sent {sent:4.0%}"


def main(n_train: int = 400, n_test: int = 200) -> None:
    Xtr, ytr, _ = dataset(range(n_train))
    Xte, yte, hand = dataset(range(100000, 100000 + n_test))
    print(f"train {len(ytr)} groups ({sum(ytr)} coordinated), test {len(yte)} groups ({sum(yte)} coordinated)\n")
    lr = LogisticRegression(max_iter=1000).fit(Xtr, ytr)
    gb = HistGradientBoostingClassifier(max_depth=3).fit(Xtr, ytr)
    for name, p, ths in (("hand weights", hand, (ev.MIN_SCORE, 0.6)),
                         ("logistic regression", list(lr.predict_proba(Xte)[:, 1]), (0.5,)),
                         ("gradient boosting", list(gb.predict_proba(Xte)[:, 1]), (0.5,))):
        for th in ths:
            print(f"{name:20} AUC {roc_auc_score(yte, p):.3f}   {at(yte, p, th)}")
    print("\nlogistic regression weights (features are shares from 0 to 1):")
    for f, w in sorted(zip(FEATURES, lr.coef_[0]), key=lambda x: -abs(x[1])):
        print(f"  {f:22} {w:+6.2f}   hand {signals.WEIGHTS[f]:.2f}")


if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:3]))
