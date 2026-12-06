# Team guide: how to use Comment Radar, and what is left

Status on 2026-11-29: the base works end to end on YouTube (fetch, sentiment, watching the video, stances,
groups, Investigator and Defense, report, follow-up questions), and it is deployed on Cloud Run as two services:
https://comment-radar-356172035728.us-central1.run.app (Columbia accounts only). 77 tests pass. What's missing
is below, by owner.

New on 2026-12-01: the report compares the comments with the video. The Watcher also
writes the video's **message** and whether each side goes with it, against it or elsewhere; the Labeler gives each
comment an **attitude** (agree, disagree, mock, none); and code finds **talking points** (what 5+ accounts say alike)
and tests whether one was **flooded** (far more bunched in time, or far younger, than the section). Flood groups are
always reviewed by the agents. Terms are in GLOSSARY.md. Deadline: repo URL on Courseworks by **Wed 12/9, 11:59pm**; presentation on 12/10.

## 1. Run it on your machine

```bash
git clone https://github.com/Jack1021ohoh/Comment_Radar.git && cd Comment_Radar
uv sync                                  # Python 3.11; first run downloads torch
cp .env.example .env                     # then fill in the values below
gcloud auth application-default login    # Gemini runs on Vertex AI with your Google login, no API key
uv run app.py                            # http://localhost:8000
uv run --group dev pytest                # 55 tests, free: they never call Gemini or YouTube
```

`.env` needs:

| Variable | What |
|---|---|
| `VERTEXAI_PROJECT` | Your own GCP project with Vertex AI enabled. The prototype used `agentic-ai-4995`; switch to yours. |
| `VERTEX_LOCATION` | `global` |
| `YOUTUBE_API_KEY` | A YouTube Data API v3 key (Google Cloud console > APIs & Services > Credentials). Never commit it. |

Close memory-hungry apps before a run. On a 16 GB Mac with swap full, the sentiment step went from 45 s to almost 5 minutes.

## 2. Use it

The live app is https://comment-radar-356172035728.us-central1.run.app: sign in with your Columbia account. While it is
scaled to zero (see Cloud Run below), the first visit takes about a minute to start. Every analysis there runs in
full, a repeat included (no saved results), so each costs about 2.5 minutes and 100k to 160k tokens.

1. Paste a YouTube video link and press **Scan comments**. A first run takes about 2 to 3 minutes and 100k to 160k Gemini tokens.
2. On your machine, leave **"Fetch the comments again"** unticked to reuse saved data (comments are kept 30 days in `data/cache/`, finished reports until the server restarts). The live app has no such box: it always runs in full. Tick it only when the video got new comments or the fetch code changed.
3. Read the report top to bottom; each section answers one question:

| Section | Question it answers |
|---|---|
| At a glance | The whole report in 3 or 4 plain sentences, written by code from the numbers below. |
| 1 Verdict | Are fake-looking accounts steering or gaming this comment section? |
| 2 Top comments | The 5 most-liked viewer comments: how old each account is, and whether a group wrote it or replies under it. The channel's own comments are shown apart. |
| 3 The video and its sides | What the video says and its message (Gemini watched the first 10 minutes); whether commenters go with it, against it or to another subject, and how many comments agree, argue or mock; what many accounts repeat, with a red "Flooded" tag when a talking point passed the flood test; how all commenters split between its sides with example comments; what viewers ask, request or complain about; and which side new accounts take against established ones. A red "Pushed by new accounts" tag means a side passed the statistical test. |
| 4 Groups | Each group of accounts acting together: the Investigator's evidence, the Defense's innocent reading, and the ruling. |
| 5 How they stand out | Every account is a dot. Closer to the centre = newer account; clockwise = order of first comment. A cluster of coloured dots near the centre = new accounts that showed up together. |
| 6 Tone | Sentiment of group comments vs everyone else (ML model). |
| 7 Timing | Comments over time, with group posts marked. |
| 8 Ask | Follow-up questions in any language; an agent searches the comments before answering. |
| All comments | Every comment with its tone, side and group; filter to check evidence. |

Sections fill in while the analysis runs; the statistics behind each fold away under "How we measured this". **Save as PDF** (next to the video title) prints the report without the comment list or chat.

Videos tested so far (good grader-task candidates once re-run on the deployed app):

| Video | What it shows |
|---|---|
| CNN, Jensen Huang reinstated: `https://www.youtube.com/watch?v=hQiUMK-QDjU` | A promotion/scam ring: 20 new accounts praising two "trading coaches" in reply threads. Kept at 95%. No side pushed. |
| CNN, ~700K Russian soldiers killed: `https://www.youtube.com/watch?v=4_RV_5-nZFg` | On 11-24, opinion steering: new accounts posted off-topic 19% vs 5% (p = 0.006); 4 accounts created within 21 minutes posted within 38 seconds. Not reproduced on 12-05 (comments fetched again on 11-26, sides now include "another subject"): off-topic 13% vs 12%, nothing pushed, no group. |
| Fox News, Dems take control of Congress: `https://www.youtube.com/watch?v=gcR_uANqXFs` | Nothing found, correctly: both sides argue, new and established accounts split the same way. |

Candidates screened with the statistics only (no Gemini run yet), 2026-11-30 and 12-01:

| Video | What the statistics show |
|---|---|
| CNN, global stocks rattled by $2.5T sell-off: `https://www.youtube.com/watch?v=NVVvLGrrfnc` | Flood: 70 accounts, half of them years old, slipped the coin name "Groknavo" into ordinary-looking comments within 82 seconds. Only the flood check catches it. |
| ABC, Tesla's flying Roadster: `https://www.youtube.com/watch?v=BYWy6SyJRZo` | Flood ("Grokvortex", 30 accounts in 5 minutes) next to real memes that repeat but aren't flooded ("flying cars before GTA 6"). Good for showing the difference. |
| Fox Business, "Everyone needs to prepare themselves": `https://www.youtube.com/watch?v=xPx9FynCbHo` | Scam rings: 20 and 32 new accounts pushing "Jennifer Huns" in reply threads. |
| "NEW EARNING APP TODAY": `https://www.youtube.com/watch?v=uXeNrZQF9zQ` | 90 new accounts with no uploads, all commenting within 22 minutes of the upload, praising a betting app. Many copy-paste groups. Hindi, Bengali and English. |
| CNN, Netanyahu loses his majority: `https://www.youtube.com/watch?v=Lc_tz-za0U4` | Nothing: no group, no talking point. A clean control. |

## 3. What is left

### Everyone

- [ ] **DESIGN.md, written by hand by the team.** No AI: it is checked with Pangram. At most 1,000 words, the 6 required sections. Claude must not write or edit it.
- [x] **README "Try it":** 3 videos (CNN promotion ring, Fox News crypto flood, Jubilee with nothing found), each checked on the deployed app on 12-05. Re-run them before grading; findings can change as comments change.
- [x] **README concepts table:** all 6 concepts are built, including "Offline eval" (`evals/`).
- [x] **submission.json:** `deploy_url` is set. Authors are set. Graders need a Columbia account to open it (IAP): check that this is fine with the course staff.
- [ ] **GitHub collaborators:** add `codeboi07`, `bhuvighosh3`, `nniishhh`, `x` (Settings > Collaborators), if the repo is private.
- [ ] **Presentation (12/10):** 4 minutes plus 1 of questions, live demo, startup pitch style. Keep a finished report open in another tab in case a live run is slow.

### Cloud Run deployment

Done on 2026-11-29; settings, commands and why are in the README's Deploy section.

- [x] Two services from one image: `comment-radar` (the app, behind IAP for `domain:columbia.edu`) and `radar-mcp` (private: only the app's service account may call it). The university blocks public services, so IAP it is.
- [x] Env vars and secret: `VERTEXAI_PROJECT`, `VERTEX_LOCATION=global`, `RADAR_MCP_URL` on the app; `YOUTUBE_API_KEY` from Secret Manager on radar-mcp only.
- [x] **Timed a fresh run:** 2.5 minutes on a 3,000-comment video. Sentiment is most of it; radar-mcp needed 8 vCPU (2 vCPU took over 6 minutes).
- [x] Continuous deployment: every push to `main` rebuilds and redeploys both services (trigger `deploy-main`, `cloudbuild.yaml`, about 6 minutes). Merging to `main` restarts both, which empties what they hold in memory. To deploy your local folder without merging, see the README's Deploy section.
- [x] No saved results on the live app (`ALWAYS_LIVE=1`, decided 2026-11-30): graders see every analysis run in full. The cache bucket was deleted.
- [ ] **Before grading:** set minimum instances back to 1 on both services (they are at 0 now to save credits), then try the 3 grader videos once to check they run end to end. Command in the README's Deploy section.
- [ ] Restrict the deployed YouTube key to the YouTube Data API (Credentials page), if it isn't already.
- [ ] Keep the service running until grades are released; scale to 0 or delete afterwards.

### ML (sentiment and scoring)

- [x] **Known sentiment errors** (`cardiffnlp/twitter-roberta-base-sentiment-latest`): non-English comments came out neutral. Tried the multilingual XLM-R, fine-tuning both models on 1,000 comments, and a linear probe (README, Sentiment eval). Fine-tuning didn't clearly help. `SENTIMENT_BACKEND=routed` (XLM-R for non-Latin text only) lifts non-English accuracy from 72% to 85%, but overall only 75.4% to 77.5% (p = 0.12), so the default stays `transformer`. Turn routed on in Cloud Run only if grader videos have many non-Latin comments, then re-time a run: it loads a second model. Still open: sarcasm and promotion.
- [x] **Offline eval** (`evals/`): a hand-labelled set (e.g. 200 comments from the cached videos) to measure sentiment accuracy and the Labeler's stance accuracy, plus the synthetic threads in `tests/synthetic.py` for group detection. This is what fills the README's "Offline eval" row.
- [x] Tried replacing the hand weights in `signals.py:score_group` with a trained model (`evals/groups/train.py`): logistic regression AUC 0.926 vs hand weights 0.937, with overlapping CIs, on 22 coordinated groups. Kept the hand weights; retrain at 70+ coordinated groups (about 10 per feature).
- [x] **Steering on political sections** (12-05): ran the full analysis on 6 cached political or news videos (README, Steering on political sections). No side was pushed by new accounts in any; the only group kept was a crypto flood under a Fox News clip.
- [ ] Known limits to report: steering by old or bought accounts isn't caught by the sides test (only new vs established is compared); the flood check catches them only when they bunch in time or share words. A ring spread thinly through a very busy thread isn't caught by account age alone. Each section has only 16–54 new accounts, so only blatant steering can pass p < 0.01. And steering that works hides itself: if new accounts seed a side and established ones follow, both end up with the same share.
- [ ] Future (after the deadline): **who started each side.** For each side, compare new accounts' share of its first comments (say the first hour) with their share later. Seeding shows as a side whose first comments are mostly new accounts, with established accounts following; a side that spreads on its own starts with the section's usual mix. Early comments lean to subscribers anyway, so compare against the section's own early mix, not the whole section.
- [x] **Checked the flood test on the real group eval** (`evals/groups/flood.py`, README: Floods on real sections). The three thresholds stay. Floods took no review place from the 148 labelled groups; 18 of the 39 flood groups were coordinated, all 21 innocent ones were fans. Short-comment bursts ("first", "early") now need accounts created together or new (`CHATTER_CHARS`): flood groups 39 → 27, sent to agents 33 → 21, all 18 coordinated kept. Labels in `evals/groups/floods_labelled.csv` on Gigi's laptop (not committed). Slide 7's "0 of 6" line can become "18 of 39 floods were real campaigns the other signals missed".
- [ ] Optional: the 8 innocent floods left are longer fan praise (a music video) and giveaway entries. Also, one operation can fill all four review places (a GTA 6 video had 8 flood groups from one campaign): merging flood groups of one section whose accounts look alike would free places.
- [ ] Optional: an eval set for the Labeler's attitude (agree, disagree, mock, none), like the sentiment one.

### MCP server

- [ ] **Cross-video lookup:** the same scam script ("Adriana Mcgrath") and 3 of the same accounts appeared under two different channels' videos. A tool that finds a masked account or a phrase across cached threads would show campaigns, not just one section.
- [ ] More platforms: Bluesky first (a fetcher like `youtube.py` returning `{"video", "comments", "accounts"}`, plus a branch in `resolve`). Meta has no usable API.
- [ ] Show it working outside our app: connect `uv run python -m radar_mcp.server` to Claude Desktop or the MCP Inspector, and add a screenshot or short note to the README. Good for the "Using your own MCP server" concept. The deployed radar-mcp works too: `gcloud run services proxy radar-mcp --region us-central1 --port 8001`, then the Inspector at `http://localhost:8001/mcp`.
- [ ] Keep the rules in `CLAUDE.md`: anticipated failures raise `ToolError`, nothing printed to stdout, names never leave the server.

## 4. Costs to watch

- Gemini: about 100k to 160k tokens per new video (watching the video is about 58k, labelling stances about 45k). A follow-up question is about 12k. Re-opening an analyzed video is free.
- YouTube: 10,000 quota units a day; a 3,000-comment video costs about 100.
- `WATCH_SECONDS=300` in `.env` halves the video cost if credits run low.
- Cloud Run: about $3 a day while both services keep one instance warm (radar-mcp's 8 vCPU is most of it); nothing while scaled to zero. Each analysis adds about 2 cents of compute. Images in Artifact Registry are about 4 GB each: delete old ones.

Where things are: [README.md](README.md) (for graders), [CLAUDE.md](CLAUDE.md) (architecture and code seams), [GLOSSARY.md](GLOSSARY.md) (terms).
