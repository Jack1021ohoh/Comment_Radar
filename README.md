# Comment Radar

Paste a YouTube video link. Comment Radar **watches the video**, reads every comment and the commenters' public profiles, and checks whether **new, fake-looking accounts steer the discussion**: whether they push one side of the story far more than established commenters do, or act together (copy-paste campaigns, promotion reply chains, bursts of brand-new accounts). An Investigator agent and a Defense agent argue each case before it reports. Every comment also gets a sentiment label from a machine-learning model, so you can see whether the groups sound different from everyone else.

It also works as a plain summary of a comment section for anyone: how commenters split on the video's subject, what the most-liked comments are and who wrote them, and the overall tone. It reports groups with evidence, never single people: accounts appear only as masked ids.

**Live app:** https://comment-radar-356172035728.us-central1.run.app (sign in with a Columbia account; see [Deploy](#deploy) for why).

**Presentation video:** https://www.youtube.com/watch?v=7Vt9_QWbq9I (6 minutes, with a demo of the live app).

## Try it

Checked on the live app in December 2026. Comments keep arriving, so counts can move a little. YouTube also removes spam and scam comments, and the accounts behind them, over time. Once it removes a ring's comments the radar can no longer see them, so a task may show a smaller group, or none at all. That is the comment section changing, not the radar: every run fetches the comments live, never a saved copy.

1. **A promotion ring in the replies.** Paste `https://www.youtube.com/watch?v=hQiUMK-QDjU` (CNN, Jensen Huang reinstated as Nvidia CEO). You should see "Coordinated activity found" and a group of about 20 accounts, all under two weeks old with no uploads, praising the same trading advisors in reply threads. The Defense's innocent reading doesn't hold up, and the groups' comments are far more positive than everyone else's. New accounts push no side of the debate.
2. **A flood under political news.** Paste `https://www.youtube.com/watch?v=S0czs4wMC2Q` (Fox News, Dana Perino: "This is NOT finished"). You should see "Coordinated activity found" and a flood group of about 20 accounts posting the same crypto ticker within about a minute; one of their comments is among the five most liked. Under "The video and its sides", the point is tagged "Flooded", and new accounts push no side.
3. **A heated debate with nothing to find.** Paste `https://www.youtube.com/watch?v=xTY0y2wX8WE` (Jubilee, 1 Liberal Man vs 20 MAGA Conservatives). You should see "No clear coordination found" and no groups: new and established accounts split between the sides the same way.

A first run takes about 2.5 minutes on the live app and 100k to 160k Gemini tokens (most of it watching the video); the page fills in as each step finishes. Every analysis on the live app runs in full, a repeat of the same link included: it fetches the comments again, watches the video and runs every agent, so what you see is the system running, never a saved result.

## How it works

```
link ─► radar-mcp: fetch comments + profiles ─┬─► sentiment model ───────────────────┐
                                              └─► Watcher (Gemini watches the video)  │
                                                   └─► Labeler ×N: stance of each     │
                                                       sampled comment, in parallel   │
                                                                                      ▼
   candidate groups: near-copies · reply rings · sides new accounts push · flooded talking points
                                                                                      │
                        ┌──────────── one per group, in parallel ─────────────────────┘
                        ▼
                  Investigator ─► Defense ─► (guardrail) ─► verdict in code ─► Reporter ─► page
```

1. **radar-mcp** reads the comment section from the YouTube Data API as whole reply threads (a comment and every reply under it), newest first, up to 3,000 comments, plus each commenter's channel (creation date, uploads, subscribers). See [How much of a section it reads](#how-much-of-a-section-it-reads).
2. A **sentiment model** (`cardiffnlp/twitter-roberta-base-sentiment-latest`, on CPU) labels every comment negative, neutral or positive.
3. **Watcher**: Gemini watches the first 10 minutes of the video (low resolution, about 55k tokens at most) and writes what it says, its **message** (what it wants viewers to take away), and the 2 to 4 **sides** commenters take on it, each marked as going with the message, against it, or elsewhere (another question). **Labelers** (Gemini flash-lite, in parallel batches) give a stance to every comment by a new account (under 180 days old) and to a random sample of 600 other comments, a **kind** (a question, a request to the creator, a complaint about the video itself, praise, a joke, or none of these), and an **attitude** to the message: agree, disagree, mock, or none. From these the report estimates how many commenters follow the video, turn against it, or pull to another subject, and how many comments reject or mock it while pushing something else (a **pivot**: "not A, look at B"). Code then compares new and established accounts side by side: a side new accounts take far more often (Fisher's exact test, p < 0.01 after a Bonferroni correction, at least 1.5× as often) is **pushed**, and the new accounts pushing it become a candidate group.
4. **Signals** link two accounts when their comments are near-copies, or when young accounts crowd a stretch of one reply thread more than chance allows (a binomial test against the section's own rate of young accounts, p < 0.001). Linked accounts form candidate groups, each scored from 0 to 1.
5. **Talking points and floods** (over every comment, no model): a talking point is something at least 5 accounts say alike, either in nearly the same words or with the same word, such as a name, app or coin. It is **flooded** when its accounts first said it within 5, 15 or 60 minutes far more often than the section's own pace allows, or are far more often new accounts than the section's commenters (binomial tests, p < 0.0001 after a Bonferroni correction over every word and point tested, and at least 5× tighter than the section). Repetition alone is not a flood: real viewers repeat "Stand with Ukraine" or "flying cars before GTA 6" too, and fans racing to write "first" under a new upload bunch in time, so a burst of short comments counts only when its accounts were created together or are new ([Floods on real sections](#group-detection-eval)). A flooded point's accounts become a flood group, which the agents always review. On cached sections this found 70 accounts slipping one crypto coin's name into ordinary-looking comments within 82 seconds, and flagged no point in six ordinary news sections.
6. For each strong candidate (and every flood group), an **Investigator** makes the case with the MCP tools, then a **Defense** looks for the innocent explanation (a premiere, a fan community, a popular phrase) and keeps, downgrades or dismisses it. For a promotion or scam ring the Investigator also writes a plain warning for viewers (what the pitch is, what not to do).
7. Code decides the verdict from their structured outputs; a **Reporter** writes the headline and suggests 3 follow-up questions for this video.
8. **Ask the radar**: follow-up questions in any language. An Analyst agent answers with the same MCP tools (it can search and count comments), so answers carry numbers from the data.

On Cloud Run this is two services: the app (the page, the order of steps, every Gemini call) and radar-mcp (YouTube, the data, the sentiment model, the statistics). They talk only over MCP. See [Deploy](#deploy).

## What the page shows

The report reads top to bottom, plain answers first and the evidence under them:

- **At a glance**: a few plain sentences (any groups, with the viewer warning for a scam ring; how commenters split; whether they follow the video's message; any flooded talking point; what viewers ask or complain about; the tone; whether groups wrote or reply under the top comments). Code writes them from the report's numbers, not a model, so they always match the sections below.
- **1. Verdict**: whether accounts acted together, and the Reporter's headline.
- **2. Top comments**: the 5 most-liked viewer comments, each with its account's age and a warning when a group that held up wrote it or replies under it. The channel's own comments are shown apart: its most-liked one (often the pinned one; the YouTube API doesn't say which is pinned) and a count of its replies.
- **3. Sides**: what the video says and its message; whether the comments follow it (commenters with the video, against it, on another subject, and how many comments agree, argue or mock); what many accounts repeat, with any flooded talking point flagged and its test; how all commenters split between its sides, with the most-liked comments for each (never from a group that held up); what else comes up (shares of questions, requests, complaints, praise and jokes, with examples); and whether new accounts take a side far more often than established ones.
- **4–7. Groups, Accounts, Tone, Timing**: the evidence for each group, every account as a dot, sentiment, and when comments arrived.
- **8. Ask**: follow-up questions, with the Reporter's suggestions for this video.

The statistics behind each section (tests, thresholds, how a share is estimated) fold away under **How we measured this**.

- **Results as they're ready.** The pipeline sends the page a `preview` after the comments are fetched (top comments and the comment list appear) and again after the groups are found (sides, tone, timing, the plot). The verdict and the reviewed groups come last. Sections still waiting say what they wait for.
- **Sharing.** The address bar becomes a link that analyzes that video (`/?url=<video link>`); it opens for Columbia accounts only, and on the live app it runs a fresh analysis. **Save as PDF** prints the report with a print layout: light colours, the date the comments were fetched, the method notes open, and without the comment list, the chat or the controls. A PDF can go to anyone.

## How much of a section it reads

The unit is the **reply thread**, not the comment. Rings that bait viewers live in the replies: under one video in our tests, 20 new accounts promoted two "trading coaches" in 21 comments across two reply threads. Our first version read only the replies YouTube sends along with each thread (up to 5) and saw 6 of those 21 comments. Reading threads whole is what makes rings like this visible.

- **Up to 3,000 comments, the section is read in full.** Every thread, every reply. The baseline rates (young accounts, uploads, timing) are then exact for the section, with no sampling error, and a group is compared with the whole section it sits in.
- **Above 3,000, the newest threads are read whole and older ones are skipped.** The page says how much was read. Threads are never cut and never sampled at random: a ring sits in one thread, so a random sample of 30% of the comments keeps 3 or more of a 5-account ring only 16% of the time (binomial, n = 5, p = 0.3), and a group needs 3.
- **Why 3,000.** It is a time limit, not a statistical one: graders wait at most 5 minutes per task, and the sentiment model runs on a CPU (about 6 ms a comment on an Apple Silicon laptop, about 45 ms on radar-mcp's 8 Cloud Run vCPUs). At 3,000 a first run takes about 2.5 minutes on the live app. `MAX_COMMENTS` raises it, up to 10,000.

When a thread is busy, young accounts appear in it by chance. The radar tests each stretch of replies between two young accounts: if young accounts are, say, 4% of the section, 5 young accounts in 6 consecutive replies has a chance of about 1 in 1.7 million, while 2 in 20 happens 19% of the time. Because many stretches are tested, a link needs p < 0.001.

Stances are sampled, not read in full: every new account is labelled, but established accounts are a random sample of 600 comments, so their share of a side is within about ±4 points (95%). The page draws that interval. The overall split ("about 29% say …") weights the two kinds by how many of each commented, since a plain count of labelled accounts would over-count new accounts. The unit is the account (each counts once, with the side most of its comments take), so one prolific commenter can't tip a side.

## Sentiment eval

A test set of 240 comments from 3 cached videos, stratified across non-English, promotion, possible sarcasm and general comments. Claude labelled them against written rules ([CRITERIA.md](evals/sentiment/CRITERIA.md): label the emotion shown, not the opinion; sarcasm and demands to punish count as negative). A human relabelled 71 of them, and those labels win. Human and Claude agree on 73% of comments, which sets a ceiling on how much any model can measurably improve.

| Model | Accuracy | Macro-F1 |
|---|---|---|
| VADER | 40.8% | 0.375 |
| twitter-roberta (default) | 75.4% | 0.743 |
| XLM-R, multilingual | 73.3% | 0.670 |
| Linear probe (mpnet + logistic regression) | 67.1% | 0.605 |
| XLM-R, fine-tuned on 1,000 comments | 75.4% | 0.734 |
| twitter-roberta, fine-tuned on 1,000 comments | 76.2% | 0.743 |
| **Routed**: roberta, XLM-R for non-Latin text | **77.5%** | **0.756** |

Fine-tuning didn't clearly help. Routing helps most on non-English comments (72% → 85% accuracy). Its gain over the default is +2.1 points, but the 95% CI is [0.0, +4.6] and McNemar's test gives p = 0.12, so it isn't significant. Routing costs about 4 ms more per comment. The default stays `transformer`; turn routing on with `SENTIMENT_BACKEND=routed`. SetFit was too slow to finish on a laptop.

Comment data and labels are not committed (YouTube data must be deleted after 30 days). To rebuild: `make_sheet.py` → label → `python -m evals.sentiment.evaluate transformer routed`.

## Group detection eval

**Real groups.** `find_groups` ran on 164 recent YouTube comment sections (301k comments, free: no model calls) and found 536 candidate groups. A labelled set of 148 holds every reply-chain group plus a sample of copy-paste groups weighted towards high scores. Claude labelled them against written rules ([CRITERIA.md](evals/groups/CRITERIA.md)); a human checked 20 and agreed on 13 of 15 (87%), and human labels win. 22 are coordinated (finance "advisor" rings, a book promotion, scam bait, identical-praise bots), 126 innocent (stock phrases, fans reacting to the same moment).

| MIN_SCORE | Coordinated kept | Innocent sent to the agents |
|---|---|---|
| 0.35 (before) | 22/22 | 111/126 |
| **0.5 (now)** | **22/22** | **38/126** |
| 0.55 | 17/22 | 21/126 |

The hand weights rank groups well (ROC AUC 0.937). The threshold was the problem: at 0.35 nearly every innocent group cost an Investigator and a Defense run, and could take a real group's place in the top `MAX_INVESTIGATED`. `MIN_SCORE` is now 0.5.

**Trained weights don't beat the hand weights.** Leave-one-video-out over 78 videos:

| Model | AUC [95% CI] |
|---|---|
| **Hand weights** | **0.937** [0.88–0.98] |
| Logistic regression | 0.926 [0.87–0.98] |
| Logistic regression, weights ≥ 0 | 0.901 [0.84–0.96] |
| Gradient boosting | 0.892 [0.82–0.96] |

With 22 coordinated groups there is too little to learn from. The learned weights point the same way as the labelling rules (accounts created together and young accounts matter most), but moving the hand weights that way lowered AUC every time. Retrain when there are 50–100 coordinated groups: `evals/groups/train.py`.

**Known trolls slip through.** As a recall check, comments by accounts Reddit identified as Russian Internet Research Agency trolls ([Zannettou et al. 2019](https://zenodo.org/records/2558433), CC BY 4.0; evaluation only, as Reddit's terms bar training on its data) were mixed into real YouTube sections: 92 Reddit threads where 3 or more trolls commented, keeping their text, reply links and timing. `find_groups` caught **1 of 92**. The trolls used old accounts (median 450 days), wrote their own comments and rarely replied to each other, so no link fires. The radar catches crude campaigns (scam rings, bots, copy-paste) but not careful operators with aged accounts. One trace they leave: 64% of their comments fall in Moscow working hours (9:00–19:00), against an audience in the US. Run it with `python -m evals.groups.reddit_trolls` (data in `data/external/`, not committed).

**Floods on real sections.** `python -m evals.groups.flood` reruns `find_groups` on the 164 sections. Floods leave the labelled groups alone: none of the 148 lost its review place to a flood group, and 7 of the 22 coordinated groups hold a flooded point against 0 of the 126 innocent ones. The flood test also found groups the other signals miss. Its 39 flood groups were labelled the same way (Claude first, a human checked all 39 and agreed on 32 of 32 definite labels): 18 coordinated, in about 9 operations (a crypto coin slipped into F1 and MrBeast comments by 70–118 accounts, template praise from accounts 0–5 days old under a GTA 6 video, books promoted under unrelated videos, a gambling site), and 21 innocent. Most innocent ones were fans racing to a new upload ("first", "early", "under 1 min"). Every coordinated flood had a median comment of 61+ characters, and every one of 30 or fewer was fans, so a timing flood of short comments (median ≤ 40 characters, `CHATTER_CHARS`) now counts only when 80% of its accounts were created within 14 days, or they pass the young-account test:

| | Flood groups | Sent to the agents | Coordinated kept | Innocent |
|---|---|---|---|---|
| Before | 39 in 22 sections | 33 | 18/18 | 21 |
| **After** | **27 in 13 sections** | **21** | **18/18** | **8** |

On one gaming video, run in full before and after: two "first" floods had taken two of the four review places, so a copy-paste group above `MIN_SCORE` was never reviewed (the Defense dismissed both floods). After the change that group was reviewed, and the review step took 8.4 s instead of 13.5 s, with 10% fewer Investigator and Defense tokens.

**Steering on political sections.** The 164-section eval runs without stances (no model), so it never tests the sides check. On 2026-12-05 the full analysis ran on 6 cached political or news sections (CNN on Russian losses in Ukraine, Fox News with Dana Perino, Jubilee's "1 Liberal vs 20 MAGA", the Majority Report, the Washington Post on the 2026 election, Keith Edwards on Trump), about 135k Gemini tokens each. No side was pushed by new accounts: on heated left-and-right topics new and established accounts split the same way (closest: off-topic 9% vs 4% under the Trump video, p = 0.31). The agents kept one group, a flood of 21 accounts promoting a crypto token under the Fox News clip, and dismissed one copy-paste group. Two limits: each section had only 16 to 54 new accounts, so only blatant steering passes the test; and steering that works hides itself, since if new accounts seed a side and established ones follow, both end with the same share. A next test would ask **who started each side**: whether new accounts make up far more of a side's first comments than of its later ones, against the section's own early mix (early comments lean to subscribers anyway).

**Made-up groups.** Training on generated sections (`tests/synthetic.py`) learned the generator, not the world: it weighted near-copies as *innocent*. The generated eval stays as a free regression check: `python -m evals.groups.evaluate`.

Comment data and labels are not committed (YouTube data must be deleted after 30 days). To rebuild: `collect.py` → `make_sheet.py` → label → evaluate.

## Course concepts

| Concept | Group | Where |
|---|---|---|
| Using your own MCP server | Coding Agents | [radar_mcp/server.py](radar_mcp/server.py), deployed as its own Cloud Run service; connected over Streamable HTTP in [agent/pipeline.py](agent/pipeline.py) (`radar_server`) and [agent/remote.py](agent/remote.py) (ID token, reconnect) |
| Parallel fan-out | Multi-Agent | [agent/pipeline.py](agent/pipeline.py): `label_stances` (Labeler batches) and `review` (every group), each with `asyncio.gather` |
| Generator/Critic | Multi-Agent | Investigator and Defense: [agent/pipeline.py](agent/pipeline.py), [agent/prompts.py](agent/prompts.py) |
| Structured output | Tools | [agent/schemas.py](agent/schemas.py) |
| Guardrails | Tools | [agent/guardrails.py](agent/guardrails.py) (output), `check_url` in [app.py](app.py) (input) |
| Offline eval | Evaluation | `evals/` (see [Sentiment eval](#sentiment-eval), [Group detection eval](#group-detection-eval)) |

## Run it locally

Team setup, how to read a report, and what is left to do: [TEAM.md](TEAM.md).

```bash
uv sync                      # Python 3.11
cp .env.example .env         # set VERTEXAI_PROJECT and YOUTUBE_API_KEY
gcloud auth application-default login
uv run app.py                # http://localhost:8000
uv run --group dev pytest    # tests; they never call a model or YouTube
```

The app starts radar-mcp as a subprocess. To run them as two services, as on Cloud Run: `uv run --env-file .env python -m radar_mcp.server --http` (port 8001), then `RADAR_MCP_URL=http://127.0.0.1:8001/mcp uv run app.py`.

## Deploy

Two Cloud Run services from one image (the `Dockerfile`), in project `ieor-4570-509700`, region `us-central1`:

| | `comment-radar` (the app) | `radar-mcp` (the MCP server) |
|---|---|---|
| URL | https://comment-radar-356172035728.us-central1.run.app | https://radar-mcp-356172035728.us-central1.run.app/mcp |
| Runs | `uv run app.py` (the image's default) | `uv run --no-dev python -m radar_mcp.server --http` (stateless HTTP at `/mcp`) |
| Who can reach it | Columbia accounts only: IAP on the service, `roles/iap.httpsResourceAccessor` for `domain:columbia.edu` (the university blocks public services) | Only the app's service account: Cloud Run IAM, `roles/run.invoker` |
| Size | 1 GiB, 1 vCPU | 4 GiB, 8 vCPU, second-generation environment (the sentiment model runs on CPU) |
| Env | `VERTEXAI_PROJECT`, `VERTEX_LOCATION=global`, `RADAR_MCP_URL=https://<radar-mcp URL>/mcp`, `ALWAYS_LIVE=1` | `YOUTUBE_API_KEY` from Secret Manager (`youtube-api-key`); `OMP_NUM_THREADS` and `MKL_NUM_THREADS` = the vCPU count (the image already sets `HOST` and `PORT`) |
| Service account | `radar-app`: Vertex AI User; Cloud Run Invoker on `radar-mcp` | `radar-mcp`: Secret Manager Secret Accessor on the key |

Both: request timeout 900 s, at most 1 instance. Reports live in the app's memory and threads in radar-mcp's:

- **For grading, minimum instances 1** on both, so a grader doesn't wait about a minute for the services to start, and follow-up questions work.
- **Otherwise, minimum instances 0**, to save credits: nothing is billed while idle, but the first visit after a quiet spell takes about a minute to start.

```bash
for s in comment-radar radar-mcp; do gcloud run services update $s --region us-central1 --min-instances 1; done   # 0 to scale down
```

**No saved results on Cloud Run.** `ALWAYS_LIVE=1` makes the app run every analysis in full: it never serves a finished report again, and radar-mcp fetches the comments again instead of reusing a thread. Graders should see the system run, not a copy of an earlier run. radar-mcp has no `CACHE_DIR` there, so it writes nothing to disk; a report and its thread stay in memory only so follow-up questions can use them, until the services restart. Each run costs the full 2.5 minutes and 100k to 160k Gemini tokens. Locally `ALWAYS_LIVE` is off and threads are kept in `data/cache/` (30 days, YouTube's limit), so testing doesn't spend credits again; tick "Fetch the comments again" for a fresh run. (Until 2026-11-30 radar-mcp kept threads in a Cloud Storage bucket; it was deleted.)

**Deploying a change.** Both services run one image, built from the `Dockerfile` (Python, the libraries, the sentiment model and the code). [cloudbuild.yaml](cloudbuild.yaml) builds it (about 6 minutes), pushes it to the `comment-radar` image repository, then points radar-mcp and then the app at it; each service keeps its other settings. Run it either way:

- **Merge to `main`**: the trigger below runs it on GitHub's copy of `main`. Watch it under Cloud Build > History.
- **From your machine**, to deploy what is in your folder (committed or not; commit first so the image tag names a commit):

  ```bash
  P=ieor-4570-509700
  gcloud builds submit . --config cloudbuild.yaml --region us-central1 \
    --service-account=projects/$P/serviceAccounts/radar-deploy@$P.iam.gserviceaccount.com \
    --substitutions=SHORT_SHA=$(git rev-parse --short HEAD)
  ```

A change to code (`*.py`, `static/`, `Dockerfile`, dependencies) needs a build. A change to a Cloud Run setting (CPU, memory, instances, env vars) doesn't: `gcloud run services update <service> --region us-central1 ...` applies it in about a minute. Every build adds a 4 GB image: delete the ones no service uses (`gcloud artifacts docker images list us-central1-docker.pkg.dev/$P/comment-radar --include-tags`).

**Continuous deployment.** The Cloud Build trigger `deploy-main` runs [cloudbuild.yaml](cloudbuild.yaml) on every push to `main`: it builds the image once (about 6 minutes), then updates radar-mcp and then the app to it. Only the image changes; each service keeps its settings. Pushes that change only docs, tests or evals are skipped. The trigger runs as `radar-deploy`, which may push to the `comment-radar` image repository, update the two services (Cloud Run Developer on each) and act as `radar-app` and `radar-mcp`. The GitHub connection is `github` (Cloud Build, 2nd gen, `us-central1`), through the Google Cloud Build app on Jack1021ohoh.

**First-time setup**, for reference (APIs: Cloud Run, Cloud Build, Artifact Registry, Secret Manager, IAP, Vertex AI, YouTube Data, Cloud Resource Manager):

```bash
P=<project-id>; N=<project-number>; R=us-central1; IMAGE=$R-docker.pkg.dev/$P/comment-radar/radar:<commit>
gcloud builds submit . --tag $IMAGE --region $R --machine-type e2-highcpu-8 --timeout 1800s
gcloud run deploy radar-mcp --image $IMAGE --region $R --service-account radar-mcp@$P.iam.gserviceaccount.com \
  --command uv --args=run,--no-dev,python,-m,radar_mcp.server,--http --no-allow-unauthenticated \
  --cpu 8 --memory 4Gi --execution-environment gen2 --timeout 900 --min-instances 1 --max-instances 1 --cpu-boost \
  --set-secrets YOUTUBE_API_KEY=youtube-api-key:latest --set-env-vars OMP_NUM_THREADS=8,MKL_NUM_THREADS=8
gcloud run services add-iam-policy-binding radar-mcp --region $R \
  --member serviceAccount:radar-app@$P.iam.gserviceaccount.com --role roles/run.invoker
gcloud run deploy comment-radar --image $IMAGE --region $R --service-account radar-app@$P.iam.gserviceaccount.com \
  --no-allow-unauthenticated --iap --cpu 1 --memory 1Gi --timeout 900 --min-instances 1 --max-instances 1 --cpu-boost \
  --set-env-vars VERTEXAI_PROJECT=$P,VERTEX_LOCATION=global,ALWAYS_LIVE=1,RADAR_MCP_URL=https://radar-mcp-$N.$R.run.app/mcp
gcloud run services add-iam-policy-binding comment-radar --region $R \
  --member serviceAccount:service-$N@gcp-sa-iap.iam.gserviceaccount.com --role roles/run.invoker
gcloud iap web add-iam-policy-binding --resource-type cloud-run --service comment-radar --region $R \
  --member domain:columbia.edu --role roles/iap.httpsResourceAccessor
```

**Why radar-mcp has 8 vCPU.** Sentiment is the slow step on Cloud Run: a 2.0 GHz cloud vCPU runs the model about 10 times slower per thread than an Apple Silicon laptop, which does the matrix math on a dedicated unit. On 3,000 comments sentiment took 340 s on 2 vCPU with PyTorch's default threads (the container sees more CPUs than its quota, so threads fight), about 200 s with `OMP_NUM_THREADS=2`, and about 140 s on 8 vCPU, which brings a first run to about 2.5 minutes. radar-mcp loads the model during startup, before it listens: with request-based billing a container gets CPU only during startup and requests. Idle cost with minimum instances 1 is about $3 a day for both services.

The app sends radar-mcp a Google ID token from its service account (`agent/remote.py`), and reconnects if radar-mcp restarted. To try radar-mcp's tools by hand: `gcloud run services proxy radar-mcp --region us-central1 --port 8001`, then point the MCP Inspector at `http://localhost:8001/mcp`.
