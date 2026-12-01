# CLAUDE.md

Guidance for Claude Code (and teammates) working in this repo.

Comment Radar finds groups of accounts that act together in a YouTube comment section. Paste a link; an MCP server fetches and scores the comments, agents argue each candidate group, and the page shows the evidence. Vocabulary is in [GLOSSARY.md](GLOSSARY.md).

## Commands

```bash
uv sync                                    # install (Python 3.11)
uv run app.py                              # web app on http://localhost:8000
uv run --group dev pytest                  # all tests; never call a model or YouTube
uv run python -m radar_mcp.server          # the MCP server alone (stdio)
uv run --env-file .env python -m radar_mcp.server --http    # the MCP server as a service on :8001/mcp; then
RADAR_MCP_URL=http://127.0.0.1:8001/mcp uv run app.py         # the app against it, as on Cloud Run
npx @modelcontextprotocol/inspector uv run python -m radar_mcp.server   # try its tools by hand
uv run python -m radar_mcp.sentiment "I love it" "This is a scam"       # try the sentiment model
```

Running the agents needs `.env` (copy `.env.example`) and `gcloud auth application-default login`. There is no Gemini API key: `api_key="unused"` in `agent/pipeline.py` is intentional, because Vertex AI uses Google credentials.

## Work rules

- `DESIGN.md` must be written by hand, by the team. Never write or edit it.
- Use the OpenAI Agents SDK (`agents`, installed as `openai-agents`) for agent features rather than writing your own.
- Vertex AI credits and YouTube quota (10,000 units a day; a 3,500-comment video costs about 120) are limited. Check changes with the tests first. Ask before running real analyses in a loop.
- `tests/conftest.py` blocks model calls and sets `SENTIMENT_BACKEND=vader`, so `pytest` is free and fast. `tests/synthetic.py` builds made-up comment sections with known groups.

## Architecture

`app.py` connects to `radar-mcp` once and keeps the connection for its lifetime (`agent/pipeline.py:radar_server`): a subprocess locally, or radar-mcp's own Cloud Run service over HTTP when `RADAR_MCP_URL` is set. `agent/remote.py` adds the Google ID token on https and reconnects after radar-mcp was down. `agent/pipeline.py:analyze` runs one analysis:

1. Code calls MCP tools: `fetch_thread`, then in parallel `analyze_sentiment` and the sides check: `stance_sample` → the Watcher (`agent/video.py`, Gemini watches the YouTube link via google-genai, not an agent) → Labeler agents in parallel batches (`label_stances`) → `save_stances`. Then `find_groups`. A failure in the sides check skips it, not the run; a thread that already has stances skips it.
2. For each group with score ≥ `MIN_SCORE` (top `MAX_INVESTIGATED`), in parallel: Investigator → Defense. Both are agents with the read-only MCP tools in `AGENT_TOOLS` and structured output (`agent/schemas.py`).
3. Code sets each group's status and confidence from the Defense verdict, and the thread's verdict (`verdict_of`).
4. Reporter writes the headline. Code calls `report_data` for everything the page draws.

Follow-ups: `POST /api/ask` runs `pipeline.ask`, an Analyst agent with the same MCP tools, on a report kept in `reports` (so the video must be analyzed in this server's lifetime). It gets `report_brief(report)` and the last `MAX_HISTORY` turns, not the comment list: it searches comments with `search_comments`.

A failed agent costs its group the review, not the run. Every agent has the `groups_not_people` output guardrail; a trip gets one rewrite, then `scrub`.

### radar_mcp (MCP owner)

- `server.py`: the tools. Anticipated failures raise `ToolError` so the client sees the message; any other exception reaches the client only as "Error executing tool <name>".
- `resolve(url)` maps a link to a platform. A new platform needs a fetcher module like `youtube.py` that returns the same `{"video", "comments", "accounts"}` shape, and a branch in `resolve` and `fetch_thread`.
- `store.py`: threads in memory plus `CACHE_DIR` (`data/cache/` locally; none on Cloud Run). YouTube data older than 30 days is deleted, not served (developer policy). On Cloud Run the app sets `ALWAYS_LIVE`, so every analysis fetches again (`refresh`); the memory copy is for follow-ups and the agents' tools.
- Names never leave the server: tools return masked ids (`signals.mask`).
- Never print to stdout in the server: it is the MCP channel. Log to stderr.
- `--http` serves stateless HTTP, so radar-mcp can restart under the app: keep state in `store`, never in the MCP session.

### Signals and ML (ML owner)

- `signals.py:find_groups`: links accounts (`similar_text`, `reply_chain`), adds steering groups from `stance_comparison` (sides new accounts push) and flood groups from `talking_points` (flooded points), groups them, computes features. It also returns `points` and `alignment` (`video_alignment`: how commenters stand to the video's message). Thresholds are the constants at the top.
- Flood groups are reviewed whatever their score (`pipeline.to_investigate`): the flood test, not the score, put them there. `WEIGHTS` and `MIN_SCORE` (tuned on the group eval) are unchanged by floods.
- `signals.py:score_group` is the seam for a trained model: features dict in, score 0-1 and signal contributions out. Keep that contract and nothing else changes.
- `sentiment.py:classify` is the seam for the sentiment model: texts in, `{"label", "score", "scores"}` out. `SENTIMENT_MODEL` swaps the Hugging Face model; the Dockerfile preloads it at build.

## Coupling that spans files

- **Event stream:** events passed to `emit` in `pipeline.py` (`step`, `preview`, `finding`, `defense`, `done`, `error`) are handled by `handle()` in `static/app.js`. `done` and `error` end the stream in `app.py`. A `preview` (stage `fetched`, then `grouped`) carries the same `PAGE_KEYS` as `done`, so `render()` draws it, and sections not ready yet show what they wait for.
- **Plot:** `report_data`'s `accounts` (age at first comment, group) feed `renderPlot` in `static/app.js`.
- **Report shape:** the `done` report in `pipeline.py` and `report_data` in `server.py` are drawn by `render*` in `static/app.js`. `Finding`/`Defense` fields are shown there too (`Finding.viewer_warning` in the group card and At a glance; `Summary.questions` as the Ask suggestions). Top comments use each comment's `likes`, `creator` (`_comment_view`) and `thread`. `renderGlance` (At a glance) restates numbers from the other sections in plain sentences: when a section's logic changes, check its sentence there too.
- **Statuses and patterns:** group `status` values in `pipeline.py` and `pattern` values in `signals.py` / `schemas.Pattern` have labels in `RULINGS` / `PATTERNS` in `static/app.js`, and plain phrases for At a glance in `PLAIN`; `schemas.Purpose` in `PURPOSES`. `HELD` (`kept`, `downgraded`) is what the page calls a group that held up.
- **Stances:** labels are a side id (`S1`..) or `signals.OTHER_STANCES`; `save_stances` drops anything else. The page names them with `stanceName` / `OTHER_STANCES` in `static/app.js`. `brief` and `stance` in the report are drawn by `renderSides` and `renderSplit` (each row's `overall` share, from `signals.stance_comparison`).
- **Message, relations and attitudes:** the Watcher's `message` and each side's `relation` (`schemas.Relation`, `signals.RELATIONS`); the Labeler's `attitude` per comment (`ATTITUDES` in `agent/schemas.py` and `radar_mcp/signals.py` must match; `save_stances` drops others). The report's `alignment` is drawn by `renderFollow`, `points` by `renderPoints` and named by `pointName` in `static/app.js` (`RELATIONS`, `ATTITUDE_TAGS`). Briefs saved before relations existed have none: `alignment` is then `None` and the page skips it.
- **Comment kinds:** the Labeler gives each labelled comment a kind too. `KINDS` in `agent/schemas.py` and `radar_mcp/signals.py` must match; `save_stances` drops others, `signals.kind_split` makes the report's `kinds`, and `KIND_NAMES` in `static/app.js` names them.
- **Agent tools:** `AGENT_TOOLS` in `pipeline.py` lists what agents may call; the prompts in `prompts.py` name those tools.
- **Env vars and import order:** `pipeline.py` reads env vars at import, so `app.py` calls `load_dotenv` first.

## Runtime

- Graders must see the system run: on Cloud Run `ALWAYS_LIVE=1` (app.py) runs every analysis in full, never a saved result. Keep it that way.
- Two Cloud Run services, each exactly one instance: the app keeps finished reports in memory by video id (`reports` in `app.py`), and radar-mcp keeps threads in memory (`store.py`). A follow-up needs both. The app is reachable only by Columbia accounts (IAP); radar-mcp only by the app's service account (Cloud Run IAM). README: Deploy.
- `YOUTUBE_API_KEY` lives with radar-mcp. The app needs it only when it starts radar-mcp as a subprocess.
- A push to `main` deploys: the Cloud Build trigger `deploy-main` runs `cloudbuild.yaml` (one image, radar-mcp then the app; about 6 minutes). Merging restarts both services, which empties the reports and threads they hold in memory (follow-ups on earlier videos stop working). To deploy from a local folder instead: README, Deploy.
- Logs: `logs/radar.log` and stderr. Each analysis saves a JSON record to `logs/runs/` (off on Cloud Run).
- The page escapes everything from the server with `esc()`: comment text is written by strangers.
