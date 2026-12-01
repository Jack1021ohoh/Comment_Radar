// Comment Radar page. Runs one analysis over Server-Sent Events (/analyze), draws the report as numbered steps
// (each: a question, a one-sentence takeaway, then the picture, with details on demand), and asks follow-ups (/api/ask).
// Everything from the server can carry comment text written by strangers: it always goes through esc().

const EXAMPLES = [
    // {label: "BBC: a promotion ring", url: "https://www.youtube.com/watch?v=..."},
];
const PATTERNS = {
    opinion_steering: "Opinion steering", steering: "New accounts pushing one side",
    talking_point_flood: "Talking-point flood", flood: "Talking-point flood",
    promotion_reply_chain: "Promotion reply chain", copy_paste_campaign: "Copy-paste campaign",
    coordinated_burst: "Coordinated burst", new_account_cluster: "New-account cluster", unclear: "Unclear pattern",
    reply_chain: "Reply chain", copy_paste: "Near-copy comments", mixed: "Mixed signals",
};
const PURPOSES = {
    steer_opinion: "Steer opinion", promote_or_scam: "Promotion or scam", harass: "Harassment",
    boost_engagement: "Boost engagement", unclear: "Purpose unclear",
};
const RULINGS = {
    kept: "Held up", downgraded: "Weakened by the Defense", dismissed: "Dismissed by the Defense", unreviewed: "Not yet reviewed",
    not_investigated: "Too weak to investigate", review_failed: "Review failed",
};
const STAMPS = { coordinated: "Coordinated<br>activity", possible: "Possible<br>coordination", none: "No clear<br>coordination" };
const SIGNAL_NAMES = {
    text_similarity: "Comments look alike", burst: "Posted within one hour", young_share: "Young accounts",
    created_cluster: "Accounts created together", same_thread_share: "In one reply thread", sentiment_uniformity: "Same tone",
    stance_push: "Push a side new accounts favour",
};
const OTHER_STANCES = { off_topic: "Off topic", promotion: "Promotion", neutral: "No side" };
// How a side stands to the video's message (signals.RELATIONS, plus none for neutral), and a comment's attitude to it.
const RELATIONS = {
    with_video: ["Goes with the video", "var(--g5)"], against_video: ["Goes against the video", "var(--g3)"],
    elsewhere: ["Pushes another subject", "var(--g4)"], none: ["Takes no side", "var(--neutral)"],
};
const ATTITUDE_TAGS = { agree: "agrees with the video", disagree: "disagrees with the video", mock: "mocks the video" };
const UNTESTED = {
    promotion: "Ads for a person, coin or service. Not tested as a side: promotion rings are checked in section 4, Groups.",
    neutral: "Questions, jokes, plain facts. Not a side, so not tested.",
};
const SENTIMENTS = ["negative", "neutral", "positive"];
const HELD = ["kept", "downgraded"];
const PAGE = 60;
const SVGNS = "http://www.w3.org/2000/svg";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (x) => (x == null ? "–" : `${Math.round(x * 100)}%`);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const gnum = (id) => ((parseInt(String(id).slice(1), 10) || 1) - 1) % 6 + 1;
const gcolor = (id) => `var(--g${gnum(id)})`;
const when = (iso, opts = { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" }) => (iso ? new Date(iso).toLocaleString("en-US", opts) : "");
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const ageText = (d) => (d == null ? "unknown" : d < 1 ? "under a day" : d < 60 ? plural(d, "day") : d < 730 ? plural(Math.round(d / 30), "month") : `${(d / 365).toFixed(1)} years`);
const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
const stanceName = (r, key) => (r.brief?.sides || []).find((s) => s.id === key)?.label || OTHER_STANCES[key] || key;
const duration = (min) => (min == null ? "" : min < 10 ? `${Math.max(0.1, min).toFixed(1)} minutes` : min < 90 ? `${Math.round(min)} minutes` : `${Math.round(min / 60)} hours`);

let source = null, timer = null, began = 0;
let live = false;  // the server runs every analysis in full (ALWAYS_LIVE): no saved copies to choose
let report = null, view = null, filter = "all", shown = PAGE, chat = [];  // report: the finished one; view: what the page shows, maybe a preview

// ------------------------------------------------------------------ theme
(function theme() {
    const root = document.documentElement;
    try { const t = localStorage.getItem("radar-theme"); if (t) root.dataset.theme = t; } catch (e) {}
    $("btn-theme").addEventListener("click", () => {
        const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
        root.dataset.theme = dark ? "light" : "dark";
        try { localStorage.setItem("radar-theme", root.dataset.theme); } catch (e) {}
    });
})();

// ------------------------------------------------------------------ landing radar
const scope = (function () {
    const ticks = $("ticks"), blips = $("blips");
    for (let a = 0; a < 360; a += 10) {
        const r1 = a % 30 === 0 ? 92 : 96, t = (a * Math.PI) / 180;
        const l = document.createElementNS(SVGNS, "line");
        l.setAttribute("x1", r1 * Math.sin(t)); l.setAttribute("y1", -r1 * Math.cos(t));
        l.setAttribute("x2", 100 * Math.sin(t)); l.setAttribute("y2", -100 * Math.cos(t));
        ticks.appendChild(l);
    }
    let hot = 0.08;
    function blip() {
        const t = Math.random() * Math.PI * 2, r = 8 + Math.random() * 88;
        const c = document.createElementNS(SVGNS, "circle");
        c.setAttribute("cx", r * Math.sin(t)); c.setAttribute("cy", -r * Math.cos(t)); c.setAttribute("r", 2.5);
        c.setAttribute("class", Math.random() < hot ? "blip hot" : "blip");
        blips.appendChild(c);
        setTimeout(() => c.remove(), 3300);
    }
    let id = setInterval(blip, 650);
    return {
        mode(m, caption) {
            $("scope").classList.toggle("fast", m === "scan");
            hot = m === "scan" ? 0.2 : 0.08;
            clearInterval(id); id = setInterval(blip, m === "scan" ? 220 : 650);
            $("scope-caption").textContent = caption;
        },
    };
})();

if (EXAMPLES.length) {
    $("examples").classList.remove("hidden");
    $("examples").innerHTML = "Try: " + EXAMPLES.map((e, i) => `<button type="button" data-i="${i}">${esc(e.label)}</button>`).join("");
    $("examples").addEventListener("click", (ev) => {
        const b = ev.target.closest("button");
        if (b) { $("url").value = EXAMPLES[b.dataset.i].url; start(); }
    });
}

// ------------------------------------------------------------------ running
$("ask").addEventListener("submit", (ev) => { ev.preventDefault(); start(); });

function start() {
    const url = $("url").value.trim();
    if (!url) return;
    if (source) source.close();
    clearInterval(timer);
    report = null; view = null; chat = [];
    $("error").classList.add("hidden");
    $("results").classList.add("hidden");
    $("stepnav").classList.add("hidden");
    $("status").classList.remove("hidden");
    $("status-title").textContent = "Reading the comments…";
    $("log").innerHTML = "";
    document.querySelectorAll("#steps li").forEach((li) => (li.className = ""));
    $("run").disabled = true;
    scope.mode("scan", "Scanning");
    began = Date.now();
    timer = setInterval(() => ($("elapsed").textContent = clock((Date.now() - began) / 1000)), 500);
    $("status").scrollIntoView({ behavior: "smooth", block: "center" });

    history.replaceState(null, "", `?${new URLSearchParams({ url })}`);  // the address bar is now a link to this report
    source = new EventSource(`/analyze?${new URLSearchParams({ url, fresh: $("fresh").checked })}`);
    source.onmessage = (m) => handle(JSON.parse(m.data));
    source.onerror = () => { if (!report) fail("The connection dropped. Try again: a finished analysis is kept, so a retry is quick."); };
}

function finish() {
    if (source) source.close();
    source = null;
    clearInterval(timer);
    $("run").disabled = false;
}

function fail(message) {
    finish();
    scope.mode("idle", "Standing by");
    $("status").classList.add("hidden");
    $("error").textContent = message;
    $("error").classList.remove("hidden");
}

function wire(text) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${clock((Date.now() - began) / 1000)}</span><div>${esc(text)}</div>`;
    $("log").appendChild(li);
    $("log").scrollTop = $("log").scrollHeight;
}

function handle(e) {
    if (e.type === "step") {
        const li = document.querySelector(`#steps li[data-step="${e.step}"]`);
        if (li) li.className = e.status === "start" ? "active" : e.status === "failed" ? "failed" : "done";
        if (e.step === "watch" && e.status === "start") wire(`Watching the first ${mmss(e.seconds)} of the video…`);
        if (e.step === "watch" && e.status === "done") wire(`The video: ${e.brief.summary} Sides: ${e.brief.sides.map((s) => `“${s.label}”`).join(", ")}.`);
        if (e.step === "watch" && e.status === "failed") wire("Couldn't read the video, so the sides check is skipped.");
        if (e.step === "stance" && e.status === "start") wire(`Reading which side ${e.comments} comments take: all ${e.new} by new accounts, and a random ${e.sampled} of the rest…`);
        if (e.step === "fetch" && e.status === "start") wire("Fetching comments and commenter profiles from YouTube…");
        if (e.step === "fetch" && e.status === "done") {
            const t = e.thread;
            $("status-title").textContent = t.title;
            wire(`${t.cached ? "Using the saved copy:" : "Fetched"} ${t.comments_fetched} comments from ${t.accounts} accounts.`);
        }
        if (e.step === "sentiment" && e.status === "start") wire("Reading the tone of every comment…");
        if (e.step === "sentiment" && e.status === "done") {
            const d = e.sentiment.distribution;
            wire(`Tone: ${pct(d.negative)} negative, ${pct(d.neutral)} neutral, ${pct(d.positive)} positive.`);
        }
        if (e.step === "signals" && e.status === "done") {
            const floods = (e.points || []).filter((p) => p.flood);
            if (floods.length) wire(`Flooded: ${floods.map((p) => `${pointName(p)} (${p.n_accounts} accounts)`).join(", ")}.`);
            const pushed = (e.stance?.rows || []).filter((x) => x.pushed);
            if (e.stance) wire(pushed.length ? `New accounts push: ${pushed.map((x) => `“${x.label}” (${x.lift ? x.lift + "×" : "only them"})`).join(", ")}.`
                : "New accounts take the same sides as established commenters.");
            wire(e.groups.length ? `Found ${plural(e.groups.length, "candidate group")}: ${e.groups.map((g) => `${g.id} (${g.accounts} accounts)`).join(", ")}.`
                : "No accounts are linked together.");
        }
        if (e.step === "investigate" && e.status === "start" && e.groups.length) wire(`Investigating ${e.groups.join(", ")}…`);
        if (e.step === "report" && e.status === "start") wire("Writing the verdict…");
    } else if (e.type === "finding") {
        wire(`${e.group_id}, Investigator: ${e.finding.headline}`);
    } else if (e.type === "defense") {
        wire(`${e.group_id}, Defense: “${e.defense.innocent_explanation.trim()}” ${e.defense.holds_up ? "holds up" : "doesn't hold up"}.`);
    } else if (e.type === "preview") {
        render(e);
    } else if (e.type === "done") {
        report = e;
        finish();
        const held = e.groups.filter((g) => HELD.includes(g.status)).length;
        scope.mode("idle", held ? `${plural(held, "group")} found` : "All clear");
        $("status").classList.add("hidden");
        render(e);
    } else if (e.type === "error") {
        fail(e.message);
    }
}

// ------------------------------------------------------------------ report
// Draws a finished report, or a preview while the analysis runs (stage "fetched": comments only; "grouped":
// everything but the agents' reviews). A section that isn't ready shows what it is waiting for.
function render(r) {
    const first = !view, draft = r.type === "preview", grouped = !draft || r.stage === "grouped";
    view = r;
    if (first) { filter = "all"; shown = PAGE; $("s-comments").open = false; }
    document.body.classList.add("has-report");
    $("results").classList.remove("hidden");
    $("stepnav").classList.remove("hidden");
    const candidates = draft ? r.groups.filter((g) => g.status === "pending").map((g) => g.id) : [];
    const sections = [
        ["s-verdict", !draft, renderVerdict, "Comes last, once the agents have reviewed any groups."],
        ["s-top", true, renderTop, ""],
        ["s-sides", grouped, renderSides, "Watching the video and reading which side commenters take…"],
        ["s-groups", !draft, renderGroups, candidates.length
            ? `Found ${plural(candidates.length, "candidate group")} (${candidates.join(", ")}). The agents are reviewing ${candidates.length === 1 ? "it" : "them"}…`
            : grouped ? "No group is strong enough to investigate. Writing the verdict…" : "Linking accounts that act together, after the tone of every comment is read…"],
        ["s-scope", grouped, renderPlot, "Comes with the groups…"],
        ["s-tone", grouped, renderTone, "Reading the tone of every comment…"],
        ["s-timing", grouped, renderTiming, "Comes with the groups…"],
        ["s-ask", !draft, renderAsk, "You can ask once the analysis is done."],
    ];
    renderVideo(r);
    renderGlance(r);
    for (const [id, ready, draw, wait] of sections) {
        $(id).classList.toggle("waiting", !ready);
        $(id).dataset.wait = ready ? "" : wait;
        if (ready) draw(r);
    }
    renderComments();
    if (first && !draft) $("results").scrollIntoView({ behavior: "smooth", block: "start" });  // a saved report: straight to it
}

function renderVideo(r) {
    const v = r.video, tok = r.stats?.tokens || {};
    const done = r.stats ? `analyzed in ${esc(r.stats.seconds)}s · ${((tok.input || 0) + (tok.output || 0)).toLocaleString()} tokens` : "still analyzing…";
    $("video").innerHTML = `<img src="https://i.ytimg.com/vi/${encodeURIComponent(v.id)}/mqdefault.jpg" alt="" loading="lazy" />
        <div><b><a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(v.title)}</a></b>
        <span>${esc(v.channel_title)} · ${done}${r.cached ? " · saved result" : ""}</span>
        <span class="coverage">${esc(coverageText(r))}</span></div>
        ${r.type === "done" ? `<button type="button" class="save" id="btn-save" title="Opens the print dialog: choose Save as PDF as the destination">Save as PDF</button>` : ""}
        <p class="print-only print-head">Comment Radar report · comments fetched ${esc(when(r.thread?.fetched_at, { year: "numeric", month: "short", day: "numeric" }))}
            · saved ${esc(new Date().toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" }))} · ${esc(location.origin)}</p>`;
}

// Save as PDF: the browser's print dialog, with the print layout in styles.css (light colours, no form, chat or
// comment list). The "How we measured this" notes open for the printout and close again after.
$("video").addEventListener("click", (ev) => { if (ev.target.closest("#btn-save")) window.print(); });
let closedNotes = [];
addEventListener("beforeprint", () => {
    closedNotes = [...document.querySelectorAll("details.method:not([open])")];
    closedNotes.forEach((d) => (d.open = true));
});
addEventListener("afterprint", () => closedNotes.forEach((d) => (d.open = false)));

// How much of the comment section the report covers. Reply threads are read whole, newest first.
function coverageText(r) {
    const c = r.coverage, n = (x) => Number(x || 0).toLocaleString();
    const read = r.comments.length, onYT = r.video.comment_count;
    if (!c || c.all_threads == null) return `Read ${n(read)} of ${n(onYT)} comments on YouTube.`;
    const replies = c.replies >= c.replies_expected ? "every reply" : `${n(c.replies)} of ${n(c.replies_expected)} replies`;
    if (c.all_threads) return `Read the whole section: ${n(read)} comments in ${n(c.threads)} threads, ${replies}.`;
    return `Read the newest ${n(c.threads)} threads in full (${n(read)} of ${n(onYT)} comments, ${replies}). Older threads were not read.`;
}

// At a glance: the report in a few plain sentences, written by code from the same numbers the sections show.
const PLAIN = {
    steering: "pushing one side of the debate", opinion_steering: "pushing one side of the debate",
    flood: "flooding the section with one talking point", talking_point_flood: "flooding the section with one talking point",
    promotion_reply_chain: "promoting someone in chains of replies", copy_paste_campaign: "posting near-identical comments",
    copy_paste: "posting near-identical comments", reply_chain: "piling into the same reply threads",
    coordinated_burst: "posting together in one burst", new_account_cluster: "new accounts created around the same time",
};
function renderGlance(r) {
    const draft = r.type === "preview", n = r.comments.length, lines = [];
    if (draft) {
        lines.push(["wait", `Read ${n.toLocaleString()} comments from ${r.accounts.length.toLocaleString()} accounts. Checking whether any of them act together…`]);
    } else {
        const held = r.groups.filter((g) => HELD.includes(g.status));
        if (held.length) {
            const wrote = held.reduce((k, g) => k + g.n_comments, 0) / Math.max(1, n);
            lines.push(["alarm", `${held.length === 1 ? "One group" : `${held.length} groups`} of accounts ${r.verdict.level === "coordinated" ? "acted" : "may have acted"} together: `
                + held.map((g) => `${g.n_accounts} accounts ${PLAIN[g.finding?.pattern || g.pattern] || "acting together"}`).join("; ")
                + `. ${held.length === 1 ? "It" : "They"} wrote ${pct(wrote)} of the comments.`]);
            held.filter((g) => g.finding?.viewer_warning?.trim()).forEach((g) => lines.push(["alarm", `⚠ ${esc(g.finding.viewer_warning.trim())}`]));
        } else if (r.groups.length) {
            lines.push(["ok", `Most of these ${n.toLocaleString()} comments look like ordinary viewers. ${r.groups.length === 1 ? "One possible group" : `${r.groups.length} possible groups`} looked suspicious at first, but none held up.`]);
        } else {
            lines.push(["ok", `These ${n.toLocaleString()} comments look like ordinary viewers: no accounts acted together.`]);
        }
    }
    const sides = (r.stance?.rows || []).filter((x) => isSide(r, x.stance) && x.overall?.share > 0).sort((a, z) => z.overall.share - a.overall.share);
    if (sides.length) {
        const pushed = (r.stance.rows || []).filter((x) => x.pushed);
        lines.push(["info", `Commenters are split: about ${sides.slice(0, 2).map((x) => `${pct(x.overall.share)} say “${esc(x.label)}”`).join(" and ")}${sides.length > 2 ? ", and smaller shares other things" : ""}.`
            + (pushed.length ? ` New accounts push ${pushed.map((x) => `“${esc(x.label)}”`).join(" and ")} far more than established commenters do.` : "")]);
    }
    const rel = relationShares(r);
    if (rel && r.brief?.message) {
        const top = Object.entries(rel).filter(([k]) => k !== "none").sort((a, z) => z[1] - a[1]);
        const parts = top.map(([k, v]) => `${pct(v)} ${RELATION_VERBS[k]}`);
        lines.push(["info", `The video's message: “${esc(r.brief.message)}” Of all commenters, about ${parts.slice(0, -1).join(", ")}${parts.length > 1 ? " and " : ""}${parts[parts.length - 1]}.`]);
    }
    (r.points || []).filter((p) => p.flood).slice(0, 2).forEach((p) => lines.push(["alarm",
        `${p.n_accounts} accounts flooded the section with ${pointName(p)}${p.relation ? `, ${FLOOD_WAYS[p.relation]}` : ""}: ${esc(p.why[0] || "")}.`]));
    const VERBS = { question: "ask a question", request: "ask the creator for something", complaint: "complain about the video itself" };
    const asks = (r.kinds?.rows || []).filter((x) => VERBS[x.kind] && x.share >= 0.05).sort((a, z) => z.share - a.share)[0];
    if (asks) {
        const ex = examplesOf(r, (c) => c.kind === asks.kind, 1)[0];
        lines.push(["info", `About ${pct(asks.share)} of comments ${VERBS[asks.kind]}${ex ? `, like “${esc(clip(ex.text.trim(), 110))}”` : ""}.`]);
    }
    const tone = r.sentiment?.all;
    if (tone?.n) {
        const [top, share] = SENTIMENTS.map((x) => [x, tone[x] || 0]).sort((a, z) => z[1] - a[1])[0];
        lines.push(["info", share >= 0.5 ? `The tone is mostly ${top} (${pct(share)} of comments).`
            : `The tone is mixed: ${SENTIMENTS.map((x) => `${pct(tone[x])} ${x}`).join(", ")}.`]);
    }
    if (!draft) {
        const t = topStats(r);
        if (t.items.length) {
            const parts = [];
            if (t.byGroup) parts.push(`${t.byGroup} ${t.byGroup === 1 ? "was" : "were"} written by a group that held up`);
            if (t.underGroup) parts.push(`${t.underGroup} ${t.underGroup === 1 ? "has" : "have"} replies from one`);
            lines.push(parts.length ? ["alarm", `Of the ${t.items.length} most-liked comments, ${parts.join(" and ")}.`]
                : ["ok", "No group wrote the most-liked comments or replies underneath them."]);
        }
    }
    $("glance").innerHTML = `<h2>At a glance</h2>
        <ul>${lines.map(([kind, text]) => `<li class="${kind}">${text}</li>`).join("")}</ul>
        <p class="subtle">${draft ? "Still analyzing: more appears here as each step finishes." : "The evidence for each point is in the sections below."}</p>`;
}

// 1. Verdict
function renderVerdict(r) {
    const level = r.verdict.level;
    const held = r.groups.filter((g) => HELD.includes(g.status));
    const heldAccounts = held.reduce((n, g) => n + g.n_accounts, 0);
    const heldComments = held.reduce((n, g) => n + g.n_comments, 0);
    $("verdict").innerHTML = `
        <div class="verdict-card ${esc(level)}">
            <div class="stamp ${esc(level)}">${STAMPS[level] || esc(r.verdict.text)}${r.verdict.top_confidence ? `<small>${pct(r.verdict.top_confidence)} confidence</small>` : ""}</div>
            <div><h3>${esc(r.summary.headline)}</h3><p>${esc(r.summary.summary)}</p></div>
        </div>
        <div class="numbers">
            <div class="number"><b>${r.comments.length.toLocaleString()}</b><span>comments read, from ${r.baseline.accounts.toLocaleString()} accounts</span></div>
            <div class="number ${held.length ? "alarm" : ""}"><b>${held.length}</b><span>${held.length === 1 ? "group" : "groups"} acting together</span></div>
            <div class="number ${held.length ? "alarm" : ""}"><b>${heldAccounts}</b><span>accounts in them, writing ${pct(heldComments / Math.max(1, r.comments.length))} of comments</span></div>
        </div>`;
}

// 2. Top comments: the most-liked viewer comments, who wrote them, and whether a group replies underneath.
// The channel's own comments are apart: its most-liked one (often the pinned one; the API doesn't say) and a count.
const TOP = 5;
function topItem(r, c, tags, below) {
    return `<div class="top-comment">
        <div class="likes"><b>${c.likes.toLocaleString()}</b><span>${c.likes === 1 ? "like" : "likes"}</span></div>
        <div><a class="open" href="${esc(r.video.url)}&lc=${encodeURIComponent(c.id)}" target="_blank" rel="noopener"
                title="Open this comment on YouTube" aria-label="Open this comment on YouTube">↗</a>
            <p class="c-text">${esc(clip(c.text.trim(), 400))}</p>
            <div class="tags">${tags.join("")}${below.length ? `<span class="tag">${below.length} ${below.length === 1 ? "reply" : "replies"}</span>` : ""}</div></div>
    </div>`;
}

function renderChannel(r, replies) {
    const own = r.comments.filter((c) => c.creator);
    if (!own.length) return "";
    const first = own.filter((c) => !c.is_reply).sort((a, z) => z.likes - a.likes)[0];
    const answers = own.filter((c) => c.is_reply).length, posts = own.length - answers;
    const counts = [posts && plural(posts, "comment"), answers && `${answers} ${answers === 1 ? "reply" : "replies"} to viewers`].filter(Boolean).join(" and ");
    return `<h4 class="sub">From the video's channel</h4>
        ${first ? `<div class="top-list channel">${topItem(r, first, [], replies[first.thread] || [])}</div>` : ""}
        <p class="subtle">The channel wrote ${counts}${first && own.length > 1 ? "; this is its most-liked comment" : ""}.
            ${own.length > 1 ? `<button type="button" class="linkish" data-f="channel">Show them all</button>` : ""}</p>`;
}

// The most-liked viewer comments and what is known about each: its account's age, and groups that held up
// among its writer or its replies. Used by section 2 and by "At a glance".
function topStats(r) {
    const young = r.settings?.young_days ?? 180;
    const account = Object.fromEntries(r.accounts.map((a) => [a.account, a]));
    const held = new Set(r.groups.filter((g) => HELD.includes(g.status)).map((g) => g.id));
    const replies = {};
    r.comments.filter((c) => c.is_reply).forEach((c) => (replies[c.thread] ||= []).push(c));
    const items = r.comments.filter((c) => !c.is_reply && !c.creator).sort((a, z) => z.likes - a.likes).slice(0, TOP).map((c) => {
        const below = replies[c.thread] || [];
        return { c, below, age: account[c.account]?.age_days, byGroup: held.has(c.group), groupReplies: below.filter((x) => held.has(x.group)) };
    });
    return { young, replies, items, byGroup: items.filter((x) => x.byGroup).length,
             underGroup: items.filter((x) => x.groupReplies.length).length,
             byYoung: items.filter((x) => x.age != null && x.age <= young).length };
}

function renderTop(r) {
    const { young, replies, items, byGroup, underGroup, byYoung } = topStats(r);
    const channel = renderChannel(r, replies);
    if (!items.length) {
        $("top-takeaway").textContent = "There are no viewer comments to show.";
        $("top").innerHTML = channel;
        return;
    }
    const cards = items.map(({ c, below, age, groupReplies }) => {
        const tags = [];
        if (age == null) tags.push(`<span class="tag">Account age unknown</span>`);
        else if (age <= young) tags.push(`<span class="tag warn">Account ${esc(ageText(age))} old</span>`);
        else tags.push(`<span class="tag ok">Account ${esc(ageText(age))} old</span>`);
        if (c.group && HELD.includes(r.groups.find((g) => g.id === c.group)?.status)) tags.push(`<span class="tag group" style="--gc:${gcolor(c.group)}">Written by group ${esc(c.group)}</span>`);
        if (groupReplies.length) {
            const ids = [...new Set(groupReplies.map((x) => x.group))].join(", ");
            tags.push(`<span class="tag alarm">⚠ ${groupReplies.length} ${groupReplies.length === 1 ? "reply" : "replies"} from group ${esc(ids)}</span>`);
        }
        return topItem(r, c, tags, below);
    });
    const parts = [];
    if (byGroup) parts.push(`${byGroup} ${byGroup === 1 ? "was" : "were"} written by a group that held up`);
    if (underGroup) parts.push(`${underGroup} ${underGroup === 1 ? "has" : "have"} replies from one`);
    const n = items.length;
    $("top-takeaway").innerHTML = (r.type === "preview" ? `The ${n} most-liked viewer comments. Whether groups wrote them or reply underneath comes when the groups are checked.`
        : parts.length ? `Of the ${n} most-liked viewer comments, <mark>${parts.join(" and ")}</mark>.`
        : `None of the ${n} most-liked viewer comments comes from a group, or has one replying underneath.`)
        + (byYoung ? ` ${byYoung} ${byYoung === 1 ? "comes" : "come"} from an account under ${young} days old, which on its own means little: people join YouTube every day.` : "");
    const partial = r.coverage && r.coverage.all_threads === false;
    $("top").innerHTML = `${channel}${channel ? `<h4 class="sub">Most-liked viewer comments</h4>` : ""}<div class="top-list">${cards.join("")}</div>
        ${method(`These are the most-liked comments we read${partial ? ", from the newest threads only, so older popular comments can be missing" : ""}. YouTube's own “Top comments” order also weighs replies and recency, so it can differ. An account counts as new when it was under ${young} days old at its first comment here.`)}`;
}

// 3. The video and its sides
function sidePair(cls, label, x) {
    const [lo, hi] = x.ci || [x.share, x.share];
    return `<div class="pair ${cls}"><span>${esc(label)}</span>
        <span class="track"><span class="fill" style="width:${(x.share * 100).toFixed(1)}%"></span>
        <span class="ci" style="left:${(lo * 100).toFixed(1)}%;width:${((hi - lo) * 100).toFixed(1)}%" title="95% interval ${pct(lo)}–${pct(hi)}"></span></span>
        <b>${pct(x.share)}</b></div>`;
}

const SIDE_COLORS = ["var(--g2)", "var(--g4)", "var(--g5)", "var(--g3)"];
const OTHER_COLORS = { neutral: "var(--neutral)", off_topic: "var(--ink-3)", promotion: "var(--g6)" };
const isSide = (r, key) => (r.brief?.sides || []).some((s) => s.id === key);
const splitColor = (r, key) => {
    const i = (r.brief?.sides || []).findIndex((s) => s.id === key);
    return i >= 0 ? SIDE_COLORS[i % SIDE_COLORS.length] : OTHER_COLORS[key] || "var(--soft)";
};
const method = (html) => `<details class="method"><summary>How we measured this</summary><p>${html}</p></details>`;
const clip = (s, n) => (s.length > n ? s.slice(0, n).replace(/\s+\S*$/, "") + "…" : s);

// What a side (or a kind of comment) sounds like: its most-liked comments, top-level first (a reply like "exactly"
// means little alone), never from a group that held up, and long enough to say something.
function examplesOf(r, test, k = 3) {
    const flagged = new Set(r.groups.filter((g) => HELD.includes(g.status)).map((g) => g.id));
    const pool = r.comments.filter((c) => test(c) && !flagged.has(c.group));
    const said = pool.filter((c) => c.text.trim().length >= 20);
    return (said.length ? said : pool).slice().sort((a, z) => (a.is_reply - z.is_reply) || (z.likes - a.likes)).slice(0, k);
}

// Does the section follow the video? Shares of commenters by how their side stands to the video's message.
const RELATION_VERBS = { with_video: "go along with it", against_video: "go against it", elsewhere: "push another subject", none: "take no side" };
const FLOOD_WAYS = { with_video: "echoing the video", against_video: "going against the video", elsewhere: "pulling the discussion to another subject", none: "taking no side" };
function relationShares(r) {
    const rows = r.alignment?.relations;
    return rows ? Object.fromEntries(rows.map((x) => [x.relation, x.share])) : null;
}
// A talking point's name: its word for a flooded name or coin, else its example, clipped.
const pointName = (p) => (p.kind === "term" && p.terms?.length ? `“${esc(p.terms[0])}”` : `“${esc(clip(String(p.example || "").trim(), 70))}”`);

function renderFollow(r) {
    const a = r.alignment, rel = relationShares(r);
    if (!a || !rel) return "";
    const att = Object.fromEntries((a.attitude?.rows || []).map((x) => [x.attitude, x.share]));
    const keys = Object.keys(RELATIONS).filter((k) => rel[k] > 0);
    const said = a.attitude ? `About ${pct(att.agree)} of comments agree with the message, ${pct(att.disagree)} argue against it and ${pct(att.mock)} mock it.` : "";
    const pivot = a.pivot_share ? ` About ${pct(a.pivot_share)} reject or mock it while pushing another subject.` : "";
    return `<h4 class="sub">Do the comments follow the video?</h4>
        <div class="split-bar">${keys.map((k) => `<span style="width:${(rel[k] * 100).toFixed(1)}%;background:${RELATIONS[k][1]}" title="${RELATIONS[k][0]}: about ${pct(rel[k])}"></span>`).join("")}</div>
        <div class="key">${keys.map((k) => `<span><i style="background:${RELATIONS[k][1]}"></i>${RELATIONS[k][0]}: about ${pct(rel[k])}</span>`).join("")}</div>
        ${said ? `<p class="follow">${said}${pivot}</p>` : ""}
        ${method(`Gemini said how each side stands to the video's message: with it, against it, or on another question (off-topic comments and promotion count as another subject). The bar is commenters, each counted once with their side, weighted as in the split below. The second line is comments: Gemini also read each labelled comment's attitude to the message (agree, disagree, mock, or none).`)}`;
}

function renderPoints(r) {
    const points = r.points || [];
    if (!points.length) return `<h4 class="sub">What many accounts repeat</h4><p class="subtle">No line, name or slogan was repeated by ${r.settings?.min_point_accounts || 5} or more accounts.</p>`;
    const cards = points.map((p) => {
        const side = p.stance ? stanceName(r, p.stance) : null;
        const facts = [`${p.n_accounts} accounts`, plural(p.n_comments, "comment"), p.span_minutes != null ? `over ${duration(p.span_minutes)}` : "",
            `${pct(p.young_share)} new accounts`, side ? `side: “${esc(side)}”` : "", p.relation ? RELATIONS[p.relation]?.[0].toLowerCase() : ""].filter(Boolean);
        return `<div class="voice point ${p.flood ? "flooded" : ""}" style="--gc:${p.flood ? "var(--red)" : "var(--ink-3)"}">
            <div class="voice-head"><b><i></i>${p.kind === "term" ? `The same word: ${pointName(p)}` : "The same words"}</b>${p.flood ? `<span class="pushed">Flooded</span>` : `<span class="subtle">Not unusual</span>`}</div>
            <small>${facts.map(esc).join(" · ")}</small>
            <div class="quotes"><blockquote>${esc(clip(String(p.example || "").trim(), 280))}</blockquote></div>
            ${p.why?.length ? `<ul class="why">${p.why.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
            <p><button class="link" type="button" data-point="${esc(p.id)}">Show its ${plural(p.n_comments, "comment")}</button></p>
        </div>`;
    }).join("");
    const st = r.settings || {};
    return `<h4 class="sub">What many accounts repeat</h4><div class="voices">${cards}</div>
        ${method(`A talking point is something at least ${st.min_point_accounts || 5} accounts say alike, over every comment read: nearly the same words (character similarity of ${st.point_similarity || 0.65} or more), or the same word, such as a name, app or coin, that many accounts write in a far tighter stretch of time than the section comments in. It is “flooded” when its accounts first said it within ${(st.flood_windows_minutes || [5, 15, 60]).join(", ")} minutes far more often than the section's own pace allows, or are far more often new accounts than the section's commenters: a binomial test, p &lt; ${st.flood_p_value || 0.0001} after correcting for every word and point tested, and at least ${st.min_flood_lift || 5}× tighter. Real viewers repeat popular lines too, so a point that isn't flooded is shown, not flagged. Accounts behind a flooded point become a group that the agents review.`)}`;
}

// What else comes up: what comments do besides taking a side (the Labeler's kind), as estimated shares of comments.
const KIND_NAMES = { question: "Questions", request: "Requests", complaint: "Complaints about the video", praise: "Praise", joke: "Jokes" };
const KIND_SHOWN = ["question", "request", "complaint"];  // the kinds worth reading examples of
function renderKinds(r) {
    // A kind that rounds to 0% is a handful of comments, maybe mislabelled: leave it out rather than show "about 0%".
    const rows = (r.kinds?.rows || []).filter((x) => KIND_NAMES[x.kind] && Math.round(x.share * 100) >= 1).sort((a, z) => z.share - a.share);
    if (!rows.length) return "";
    const voices = KIND_SHOWN.map((k) => rows.find((x) => x.kind === k)).filter(Boolean).map((x) => {
        const quotes = examplesOf(r, (c) => c.kind === x.kind);
        return `<div class="voice" style="--gc:var(--ink-3)">
            <div class="voice-head"><b><i></i>${esc(KIND_NAMES[x.kind])}</b><span>about ${pct(x.share)}</span></div>
            ${quotes.length ? `<div class="quotes">${quotes.map((c) => `<blockquote>${esc(clip(c.text.trim(), 280))}
                <cite>${plural(c.likes, "like")}${c.is_reply ? " · a reply" : ""}</cite></blockquote>`).join("")}</div>` : ""}
        </div>`;
    }).join("");
    return `<h4 class="sub">What else comes up</h4>
        <div class="key">${rows.map((x) => `<span><b>about ${pct(x.share)}</b> ${esc(KIND_NAMES[x.kind].toLowerCase())}</span>`).join("")}</div>
        <div class="voices">${voices}</div>
        ${method(`Gemini also gave each labelled comment one kind: a question, a request to the creator, a complaint about the video itself, praise, a joke, or none of these. The shares are of comments, weighted by how many comments new and established accounts wrote (${(r.kinds.labelled || 0).toLocaleString()} labelled of ${(r.kinds.comments || 0).toLocaleString()}). Examples are the most liked, leaving out groups that held up.`)}`;
}

function renderSplit(r, split) {
    const st = r.stance, sides = split.filter((x) => isSide(r, x.stance)), others = split.filter((x) => !isSide(r, x.stance));
    const voices = sides.map((x) => {
        const quotes = examplesOf(r, (c) => c.stance === x.stance);
        return `<div class="voice" style="--gc:${splitColor(r, x.stance)}">
            <div class="voice-head"><b><i></i>${esc(x.label)}</b><span>about ${pct(x.overall.share)}</span></div>
            <small>${esc((r.brief.sides || []).find((s) => s.id === x.stance)?.description || "")}${(() => { const rl = (r.brief.sides || []).find((s) => s.id === x.stance)?.relation; return rl ? ` · ${esc(RELATIONS[rl][0].toLowerCase())}` : ""; })()}</small>
            ${quotes.length ? `<div class="quotes">${quotes.map((c) => `<blockquote>${esc(clip(c.text.trim(), 280))}
                <cite>${plural(c.likes, "like")}${c.is_reply ? " · a reply" : ""}</cite></blockquote>`).join("")}</div>` : ""}
        </div>`;
    }).join("");
    return `<h4 class="sub">How commenters split</h4>
        <div class="split-bar">${split.map((x) => `<span style="width:${(x.overall.share * 100).toFixed(1)}%;background:${splitColor(r, x.stance)}" title="${esc(stanceName(r, x.stance))}: about ${pct(x.overall.share)}"></span>`).join("")}</div>
        ${others.length ? `<div class="key">${others.map((x) => `<span><i style="background:${splitColor(r, x.stance)}"></i>${esc(stanceName(r, x.stance))}: about ${pct(x.overall.share)}</span>`).join("")}</div>` : ""}
        <div class="voices">${voices}</div>
        ${method(`Gemini labelled the comments of ${(st.new_accounts + st.established_accounts).toLocaleString()} commenters: every new account and a random sample of the rest. The shares are weighted by how many of each kind commented${st.commenters ? ` (${st.commenters.toLocaleString()} in all)` : ""}, and each account counts once. Example comments are the most liked for each side, leaving out groups that held up.`)}`;
}

function renderSides(r) {
    const b = r.brief, st = r.stance;
    if (!b) {
        $("sides-takeaway").textContent = "This report has no reading of the video, so the sides check didn't run.";
        $("sides").innerHTML = `<div class="empty-card">${live ? "Scan again to retry watching the video." : "Scan again with “Fetch the comments again” ticked to watch the video and compare sides."}</div>`;
        return;
    }
    const src = b.source === "video"
        ? `Gemini watched ${b.duration_seconds && b.watched_seconds < b.duration_seconds ? `the first ${mmss(b.watched_seconds)} of ${mmss(b.duration_seconds)}` : "the whole video"}.`
        : "The video couldn't be watched; this comes from its title and description.";
    let html = `<div class="brief"><p>${esc(b.summary)}</p>${b.message ? `<p class="message"><b>Its message:</b> “${esc(b.message)}”</p>` : ""}${b.claims?.length ? `<ul>${b.claims.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}<p class="src">${esc(src)}</p></div>`;
    if (!st || !st.rows) {
        $("sides-takeaway").textContent = "The stances couldn't be read, so the sides check didn't run.";
        $("sides").innerHTML = html + renderPoints(r);
        return;
    }
    const split = st.rows.filter((x) => x.overall?.share > 0).sort((a, z) => z.overall.share - a.overall.share);
    const sideRows = split.filter((x) => isSide(r, x.stance));
    const overallText = sideRows.length
        ? `Among all commenters, about ${sideRows.map((x) => `${pct(x.overall.share)} take “${esc(x.label)}”`).join(", ")}. `
        : "";
    const pushed = st.rows.filter((x) => x.pushed);
    const top = st.rows.filter((x) => (b.sides || []).some((s) => s.id === x.stance)).sort((a, z) => z.established.share - a.established.share)[0];
    const gap = top ? Math.round((top.established.share - top.new.share) * 100) : 0;
    const topText = !top ? "" : Math.abs(gap) < 6
        ? ` The biggest side, “${esc(top.label)}”, is as common among both (${pct(top.new.share)} vs ${pct(top.established.share)}).`
        : ` The biggest side, “${esc(top.label)}”, comes ${gap > 0 ? "more from established commenters" : "more from new accounts"} (${pct(top.established.share)} vs ${pct(top.new.share)} of new accounts).`;
    const rel = relationShares(r);
    const lead = rel ? (() => {
        const [k, v] = Object.entries(rel).filter(([x]) => x !== "none").sort((a, z) => z[1] - a[1])[0];
        return `The biggest share of commenters ${{ with_video: "go along with the video", against_video: "go against the video", elsewhere: "push another subject" }[k]} (about ${pct(v)}). `;
    })() : "";
    const floods = (r.points || []).filter((p) => p.flood);
    const floodText = floods.length ? ` <mark>${floods.length === 1 ? "One talking point was" : `${floods.length} talking points were`} flooded</mark>: ${floods.slice(0, 2).map((p) => `${pointName(p)}, by ${p.n_accounts} accounts`).join("; ")}.` : "";
    $("sides-takeaway").innerHTML = lead + overallText + (pushed.length
        ? pushed.map((x) => `New accounts take “${esc(x.label)}” <mark>${x.lift ? `${x.lift}× as often` : "where established commenters don't"}</mark> as established commenters (${pct(x.new.share)} vs ${pct(x.established.share)}).`).join(" ")
        : st.new_accounts < 10 ? `Only ${plural(st.new_accounts, "new account")} commented: too few to compare sides.`
        : `New accounts don't push any side.${topText}`) + floodText;
    html += renderFollow(r);
    html += renderPoints(r);
    if (split.length) html += renderSplit(r, split);
    html += renderKinds(r);
    const rows = st.rows.filter((x) => x.new.accounts || x.established.accounts);
    html += `<h4 class="sub">New accounts against established commenters</h4><div class="sides">${rows.map((x) => `<div class="side ${x.tested ? "" : "quiet"}">
            <div class="side-head"><div><b>${esc(stanceName(r, x.stance))}</b><small>${esc((b.sides || []).find((s) => s.id === x.stance)?.description || UNTESTED[x.stance] || "Comments that push a subject the video isn't about.")}</small></div>
                ${x.pushed ? `<span class="pushed">Pushed by new accounts${x.lift ? ` · ${x.lift}×` : ""}</span>` : ""}</div>
            ${sidePair("new", `New: ${x.new.accounts} of ${x.new.of}`, x.new)}${sidePair("old", `Established: ${x.established.accounts} of ${x.established.of}`, x.established)}
        </div>`).join("")}</div>
        <div class="key"><span><i style="background:var(--red)"></i>New accounts: under ${st.young_days} days old, all ${st.new_accounts} labelled</span>
            <span><i style="background:var(--ink);opacity:.45"></i>Established accounts: a random ${st.established_accounts}</span><span>┝┥ 95% interval</span></div>
        ${method(`Each account counts once, with the side most of its comments take. A side is “pushed” when new accounts take it at least ${st.min_lift}× as often and Fisher's exact test gives p &lt; ${st.p_threshold} after correcting for the ${st.rows.filter((x) => x.tested).length} sides tested. Sides come from Gemini; it can misread sarcasm.`)}`;
    $("sides").innerHTML = html;
}

// 4. Groups
function renderGroups(r) {
    const held = r.groups.filter((g) => HELD.includes(g.status) || g.status === "unreviewed");
    const others = r.groups.filter((g) => !held.includes(g));
    if (!r.groups.length) {
        $("groups-takeaway").textContent = "No accounts acted together here.";
        $("groups").innerHTML = `<div class="empty-card">No accounts posted near-copies of each other, no new accounts crowded one reply thread, and no side was pushed by new accounts. These are the patterns that make a group.</div>`;
        return;
    }
    $("groups-takeaway").innerHTML = held.length
        ? `${plural(held.length, "group")} held up: ${held.map((g) => `<b>${esc(g.id)}</b>, ${g.n_accounts} accounts that wrote ${g.n_comments} comments`).join("; ")}.`
        : `${plural(r.groups.length, "possible group")} looked suspicious at first, but none held up.`;
    let html = held.map((g) => groupCard(g, r)).join("");
    if (others.length) {
        html += `<h4 class="subtle" style="margin:8px 0 6px">${held.length ? "Also checked" : "Checked and set aside"}</h4><ul class="also">${others.map((g) =>
            `<li><b style="color:${gcolor(g.id)}">${esc(g.id)}</b>: ${g.n_accounts} accounts, ${esc(RULINGS[g.status] || g.status).toLowerCase()}${g.defense ? `. ${esc(g.defense.reason)}` : ""}</li>`).join("")}</ul>`;
    }
    $("groups").innerHTML = html;
}

function groupCard(g, r) {
    const f = g.finding, d = g.defense;
    const why = (f ? f.evidence : g.signals.map((s) => s.text)).slice(0, 3);
    const quotes = r.comments.filter((c) => c.group === g.id).slice(0, 2)
        .map((c) => `<blockquote>${esc(c.text.length > 200 ? c.text.slice(0, 200) + "…" : c.text)}<cite>${esc(c.account)} · ${esc(when(c.published_at))}${c.is_reply ? " · reply" : ""}</cite></blockquote>`).join("");
    const meters = g.signals.map((s) => `<div class="meter"><div><span>${esc(SIGNAL_NAMES[s.name] || s.name)}</span><span>${pct(s.value)}</span></div>
        <span class="track"><span class="fill" style="width:${Math.round(s.value * 100)}%"></span></span></div>`).join("");
    const accounts = (g.account_profiles || []).map((a) => `<tr><td class="mono">${esc(a.account)}</td><td>${esc(ageText(a.age_days_at_first_comment))}</td>
        <td>${a.video_count ?? "?"}</td><td>${a.comments_here}</td></tr>`).join("");
    const defense = d ? `<div class="defense"><b>The Defense asked: could it be innocent? “${esc(d.innocent_explanation.trim())}”</b>
            <p>${d.holds_up ? "That explanation holds up." : "That explanation doesn't hold up."} ${esc(d.reason)}</p></div>` : "";
    return `<article class="group" style="--gc:${gcolor(g.id)}">
        <div class="group-top"><span class="group-name">${esc(g.id)} · ${esc(PATTERNS[f?.pattern] || PATTERNS[g.pattern] || g.pattern)}</span>
            <span class="badge ${esc(g.status)}">${esc(RULINGS[g.status] || g.status)}${g.confidence != null ? ` · ${pct(g.confidence)} confidence` : ""}</span></div>
        <h3>${esc(f ? f.headline : "Accounts linked by the statistics")}</h3>
        ${f?.viewer_warning?.trim() ? `<p class="warning">⚠ ${esc(f.viewer_warning.trim())}</p>` : ""}
        <div class="facts">${g.n_accounts} accounts · ${g.n_comments} comments · ${esc(when(g.first_at))}${g.features.span_minutes != null ? `, all within ${duration(g.features.span_minutes)}` : ""}${f ? ` · ${esc(PURPOSES[f.purpose] || "Purpose")}: ${esc(f.likely_purpose)}` : ""}${g.features.steering_stance ? ` · side: “${esc(stanceName(r, g.features.steering_stance))}”` : ""}${(() => { const p = (r.points || []).find((x) => x.id === g.features.flood_point); return p ? ` · flooded: ${pointName(p)}` : ""; })()}</div>
        <h4>Why we flagged it</h4><ul class="why">${why.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        <h4>What they wrote</h4><div class="quotes">${quotes}</div>
        ${defense}
        <details><summary>See all the evidence</summary>
            <div class="more-grid">
                <div><h4>Signals (score ${pct(g.score)})</h4>${meters}</div>
                <div><h4>The ${g.n_accounts} accounts</h4><table><tr><th>Account</th><th>Age when commenting</th><th>Videos</th><th>Comments</th></tr>${accounts}</table></div>
            </div>
            <p><button class="link" type="button" data-group="${esc(g.id)}">Show all ${g.n_comments} of their comments</button></p>
        </details>
    </article>`;
}

$("sides").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-point]");
    if (b) showComments(`point:${b.dataset.point}`);
});
$("groups").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-group]");
    if (b) showComments(b.dataset.group);
});

// 5. Accounts plot: radius = account age when it commented (log scale), angle = when it commented.
const MAX_AGE = 365 * 15, R = 200;
const radiusOf = (age) => (age == null ? R + 14 : Math.max(6, (R * Math.log10(1 + Math.max(0, age))) / Math.log10(1 + MAX_AGE)));
function jitter(s) { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) | 0; return ((h % 1000) / 1000) * 0.018; }

function renderPlot(r) {
    const accs = (r.accounts || []).filter((a) => a.first_comment_at);
    if (!accs.length) { $("scope-takeaway").textContent = "No accounts to plot."; $("plot").innerHTML = ""; return; }
    const heldIds = r.groups.filter((g) => HELD.includes(g.status)).map((g) => g.id);
    const young = accs.filter((a) => a.age_days != null && a.age_days <= 30);
    const youngHeld = young.filter((a) => heldIds.includes(a.group)).length;
    $("scope-takeaway").innerHTML = `Only <b>${young.length} of ${accs.length}</b> accounts were under a month old when they commented` +
        (youngHeld ? `, and <b>${youngHeld}</b> of them are in ${heldIds.join(", ")}. That is why the group sits near the centre.` : ".");

    // Clockwise = the order accounts first commented (clock time would pile most dots into the first hours).
    const sorted = accs.slice().sort((a, b) => (a.first_comment_at < b.first_comment_at ? -1 : 1));
    const turn = (i) => (i / sorted.length) * Math.PI * 2 * 0.96;
    const pts = sorted.map((a, i) => {
        const th = turn(i) + jitter(a.account), rr = Math.min(radiusOf(a.age_days), R + 14);
        return { a, th, x: rr * Math.sin(th), y: -rr * Math.cos(th), r: a.group ? 5.5 : 3 };
    });
    for (let it = 0; it < 6; it++) {  // push overlapping dots apart, so five same-day accounts read as five dots
        for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {
            const p = pts[i], q = pts[j], dx = q.x - p.x, dy = q.y - p.y, d = Math.hypot(dx, dy) || 0.01, min = p.r + q.r + 1;
            if (d < min) { const k = (min - d) / 2 / d; p.x -= dx * k; p.y -= dy * k; q.x += dx * k; q.y += dy * k; }
        }
    }
    let svg = `<svg viewBox="-290 -255 580 510" role="img" aria-label="Accounts by age and order of comment">`;
    svg += `<circle r="${radiusOf(1)}" class="ring"/>`;
    [[30, "1 month old"], [365, "1 year"], [1825, "5 years"]].forEach(([d, label]) => {
        const rr = radiusOf(d);
        svg += `<circle r="${rr}" class="ring"/><text class="ring-label" x="4" y="${-rr - 4}">${label}</text>`;
    });
    svg += `<circle r="${R}" class="ring outer"/>`;
    [0, 0.25, 0.5, 0.75].forEach((q, i) => {
        const a = sorted[Math.floor(q * sorted.length)], th = turn(Math.floor(q * sorted.length));
        const x = (R + 22) * Math.sin(th), y = -(R + 22) * Math.cos(th);
        svg += `<text class="time-label" x="${x}" y="${y}" text-anchor="${["middle", "start", "middle", "end"][i]}" dominant-baseline="middle">${esc(when(a.first_comment_at))}</text>`;
    });
    pts.filter((p) => !p.a.group).forEach((p) => { svg += `<circle class="dot" data-a="${esc(p.a.account)}" cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3"/>`; });
    for (const g of r.groups) {
        const members = pts.filter((p) => p.a.group === g.id);
        if (!members.length) continue;
        const cx = members.reduce((s, m) => s + m.x, 0) / members.length, cy = members.reduce((s, m) => s + m.y, 0) / members.length;
        const ring = members.slice().sort((m, n) => Math.atan2(m.y - cy, m.x - cx) - Math.atan2(n.y - cy, n.x - cx));
        const reach = Math.max(14, Math.max(...members.map((m) => Math.hypot(m.x - cx, m.y - cy))) + 10);
        const th = members.reduce((s, m) => s + m.th, 0) / members.length;  // label outside the dial, at the group's time
        const lx = (R + 48) * Math.sin(th), ly = -(R + 48) * Math.cos(th);
        const ex = cx + reach * Math.sin(th), ey = cy - reach * Math.cos(th);
        const dim = HELD.includes(g.status) ? "" : ' opacity=".4"';
        svg += `<g style="--gc:${gcolor(g.id)}"${dim}>`;
        if (members.length > 2) svg += `<polygon class="web" points="${ring.map((m) => `${m.x.toFixed(1)},${m.y.toFixed(1)}`).join(" ")}"/>`;
        svg += `<circle class="halo" cx="${cx}" cy="${cy}" r="${reach}"/><line class="leader" x1="${ex}" y1="${ey}" x2="${lx}" y2="${ly}"/>
            <text class="glabel" x="${lx}" y="${ly}" text-anchor="${Math.sin(th) >= 0 ? "start" : "end"}" dominant-baseline="middle">${esc(g.id)} · ${g.n_accounts} accounts</text>`;
        members.forEach((m) => { svg += `<circle class="dot member" data-a="${esc(m.a.account)}" cx="${m.x.toFixed(1)}" cy="${m.y.toFixed(1)}" r="5.5" fill="${gcolor(g.id)}"/>`; });
        svg += `</g>`;
    }
    $("plot").innerHTML = svg + `</svg>`;

    $("plot-legend").innerHTML = r.groups.map((g) => `<div><i style="background:${gcolor(g.id)}"></i>${esc(g.id)}: ${g.n_accounts} accounts</div>`).join("") +
        `<div><i style="background:var(--ink);opacity:.28"></i>Everyone else (${accs.filter((a) => !a.group).length})</div>`;

    const byAccount = Object.fromEntries(accs.map((a) => [a.account, a]));
    const firstText = {};
    for (const c of r.comments) if (c.account && !(c.account in firstText)) firstText[c.account] = c.text;
    const info = (acct) => {
        const a = byAccount[acct];
        if (!a) return;
        const text = firstText[acct] || "";
        $("plot-info").innerHTML = `<b class="mono">${esc(a.account)}</b>${a.group ? ` <b style="color:${gcolor(a.group)}">· ${esc(a.group)}</b>` : ""}<br>
            Account age: <b>${esc(ageText(a.age_days))}</b><br>First comment: ${esc(when(a.first_comment_at))}<br>Comments here: ${a.comments}<br>
            <p style="margin:8px 0">“${esc(text.slice(0, 140))}${text.length > 140 ? "…" : ""}”</p><button class="link" type="button" data-acct="${esc(acct)}">Show this account's comments</button>`;
    };
    $("plot").onmouseover = (ev) => { const d = ev.target.closest(".dot"); if (d) info(d.dataset.a); };
    $("plot").onclick = (ev) => { const d = ev.target.closest(".dot"); if (d) info(d.dataset.a); };
    const first = accs.find((a) => heldIds.includes(a.group));
    if (first) info(first.account); else $("plot-info").textContent = "Hover over a dot to see the account.";
}

$("top").addEventListener("click", (ev) => { const b = ev.target.closest("[data-f]"); if (b) showComments(b.dataset.f); });
$("plot-info").addEventListener("click", (ev) => { const b = ev.target.closest("[data-acct]"); if (b) showComments(`acct:${b.dataset.acct}`); });

// 6. Tone
function toneBar(label, dist) {
    const parts = SENTIMENTS.map((s) => {
        const w = Math.round((dist[s] || 0) * 100);
        return w ? `<div style="width:${w}%;background:var(--${s})" title="${s} ${w}%">${w >= 9 ? w + "%" : ""}</div>` : "";
    }).join("");
    return `<div class="bar-row"><div class="bar-head"><b>${esc(label)}</b><span>${plural(dist.n, "comment")}</span></div><div class="bar">${parts}</div></div>`;
}

function renderTone(r) {
    const s = r.sentiment;
    if (s.grouped.n) {
        const [name, diff] = SENTIMENTS.map((x) => [x, (s.grouped[x] || 0) - (s.organic[x] || 0)]).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))[0];
        const pts = Math.round(Math.abs(diff) * 100);
        $("tone-takeaway").innerHTML = pts >= 10
            ? `Group comments are <mark>${pts} percentage points ${diff > 0 ? "more" : "less"} ${name}</mark> than everyone else's (${pct(s.grouped[name])} vs ${pct(s.organic[name])}).`
            : "The groups sound about the same as everyone else.";
    } else {
        $("tone-takeaway").textContent = `Most comments read as ${SENTIMENTS.slice().sort((a, b) => (s.all[b] || 0) - (s.all[a] || 0))[0]}: ${pct(s.all.negative)} negative, ${pct(s.all.neutral)} neutral, ${pct(s.all.positive)} positive.`;
    }
    $("sentiment").innerHTML = (s.grouped.n ? toneBar("Comments from the groups", s.grouped) + toneBar("Everyone else", s.organic) : toneBar("All comments", s.all)) +
        `<div class="key">${SENTIMENTS.map((x) => `<span><i style="background:var(--${x})"></i>${x}</span>`).join("")}</div>
        ${method(`A machine-learning model (${esc(r.sentiment_model)}) reads each comment as negative, neutral or positive. It can misread sarcasm and non-English comments.`)}`;
}

// 7. Timing
function renderTiming(r) {
    const bins = r.timeline.bins || [], size = r.timeline.bin_minutes;
    if (!bins.length) { $("timing-takeaway").textContent = "No timestamps."; $("timeline").innerHTML = ""; return; }
    const peak = bins.reduce((a, b) => (b.total > a.total ? b : a));
    const unit = size >= 1440 ? "day" : size >= 60 ? (size === 60 ? "hour" : `${size / 60} hours`) : `${size} minutes`;
    const g = r.groups.find((x) => HELD.includes(x.status));
    $("timing-takeaway").innerHTML = `Comments peaked at <b>${peak.total} per ${unit}</b> around ${esc(when(peak.start))}.` +
        (g ? ` ${esc(g.id)} posted all ${g.n_comments} of its comments within <b>${duration(g.features.span_minutes)}</b>, starting ${esc(when(g.first_at))}.` : "");
    const W = 700, H = 170, max = Math.max(peak.total, 1), bw = W / bins.length;
    let svg = `<line x1="0" x2="${W}" y1="${H}" y2="${H}" stroke="var(--ink)" stroke-width="1.2"/>`;
    bins.forEach((b, i) => {
        const x = i * bw + 0.5, w = Math.max(bw - 2, 1.5), th = (b.total / max) * (H - 14);
        const groups = Object.entries(b.groups);
        svg += `<g><title>${esc(`${when(b.start)}: ${b.total} comments${groups.length ? " · " + groups.map(([k, n]) => `${k}: ${n}`).join(", ") : ""}`)}</title>
            <rect x="${x}" y="${H - th}" width="${w}" height="${th}" rx="1.5" fill="var(--ink)" opacity=".2"/>`;
        let y = H;
        for (const [k, n] of groups) {
            const h = Math.max((n / max) * (H - 14), 4);
            y -= h;
            svg += `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${gcolor(k)}"/>`;
        }
        const marked = groups.filter(([k]) => r.groups.some((x) => x.id === k && HELD.includes(x.status)));
        if (marked.length) {
            const top = Math.min(H - th, y) - 8;
            svg += `<text x="${x + w / 2}" y="${top}" text-anchor="middle" font-family="var(--sans)" font-size="13" font-weight="800" fill="${gcolor(marked[0][0])}">▼ ${esc(marked.map(([k]) => k).join(", "))}</text>`;
        }
        svg += `</g>`;
    });
    const label = (x, anchor, text) => `<text x="${x}" y="${H + 18}" text-anchor="${anchor}" font-family="var(--sans)" font-size="12" fill="var(--ink-3)">${esc(text)}</text>`;
    svg += label(0, "start", when(bins[0].start)) + label(W, "end", when(bins[bins.length - 1].start));
    $("timeline").innerHTML = `<svg viewBox="0 0 ${W} ${H + 26}" preserveAspectRatio="none" role="img" aria-label="Comments over time">${svg}</svg>
        <div class="key"><span><i style="background:var(--ink);opacity:.2"></i>All comments per ${unit}</span>${r.groups.filter((x) => HELD.includes(x.status)).map((x) => `<span><i style="background:${gcolor(x.id)}"></i>${esc(x.id)}</span>`).join("")}</div>`;
}

// 8. Ask a follow-up
function suggestions(r) {
    const own = (r.summary?.questions || []).map((q) => String(q).trim()).filter(Boolean);
    if (own.length >= 2) return own.slice(0, 3);
    const g = r.groups.find((x) => HELD.includes(x.status));
    if (g) return [`What does ${g.id} want readers to believe?`, `When were ${g.id}'s accounts created?`, "What do established commenters mostly say?"];
    return ["Why was nothing flagged?", "Which side do most commenters take, and why?", "What do the new accounts say?"];
}

function renderAsk(r) {
    $("chat").innerHTML = "";
    $("suggest").innerHTML = suggestions(r).map((q) => `<button type="button">${esc(q)}</button>`).join("");
}

$("suggest").addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (b) { $("question").value = b.textContent; askQuestion(); }
});
$("ask-form").addEventListener("submit", (ev) => { ev.preventDefault(); askQuestion(); });
$("question").addEventListener("keydown", (ev) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); askQuestion(); } });

function prose(text) {
    // A small, safe Markdown: escape first, then line by line: "- " / "1." lists, paragraphs, **bold**, `code`.
    const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
    const ITEM = /^\s*([-*•]|\d+[.)])\s+/;
    let html = "", list = null, para = [];
    const flushPara = () => { if (para.length) html += `<p>${para.join("<br>")}</p>`; para = []; };
    const flushList = () => { if (list) html += `<${list.tag}>${list.items.map((i) => `<li>${i}</li>`).join("")}</${list.tag}>`; list = null; };
    for (const line of esc(text).split("\n")) {
        const m = line.match(ITEM);
        if (m) {
            flushPara();
            const tag = /\d/.test(m[1]) ? "ol" : "ul";
            if (!list || list.tag !== tag) { flushList(); list = { tag, items: [] }; }
            list.items.push(inline(line.replace(ITEM, "")));
        } else if (!line.trim()) {
            flushPara(); flushList();
        } else {
            flushList();
            para.push(inline(line));
        }
    }
    flushPara(); flushList();
    return html;
}

async function askQuestion() {
    const question = $("question").value.trim();
    if (!question || !report) return;
    $("question").value = "";
    $("ask-btn").disabled = true;
    const turn = document.createElement("div");
    turn.className = "turn";
    turn.innerHTML = `<div class="q">${esc(question)}</div><div class="a wait">Searching the comments</div>`;
    $("chat").appendChild(turn);
    turn.scrollIntoView({ behavior: "smooth", block: "nearest" });
    const answer = turn.querySelector(".a");
    try {
        const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ url: report.url, question, history: chat }) });
        const body = await res.json();
        if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
        chat.push({ question, answer: body.answer });
        const tok = body.tokens || {};
        answer.className = "a";
        answer.innerHTML = `${prose(body.answer)}<div class="cost">${body.seconds}s · ${((tok.input || 0) + (tok.output || 0)).toLocaleString()} tokens</div>`;
    } catch (e) {
        answer.className = "a err";
        answer.textContent = `Couldn't answer: ${e.message}`;
    } finally {
        $("ask-btn").disabled = false;
    }
}

// ------------------------------------------------------------------ all comments
function matches(c, f) {
    if (f === "all") return true;
    if (f === "grouped") return !!c.group;
    if (f.startsWith("acct:")) return c.account === f.slice(5);
    if (f === "channel") return !!c.creator;
    if (SENTIMENTS.includes(f)) return c.sentiment === f;
    if (f.startsWith("stance:")) return c.stance === f.slice(7);
    if (f.startsWith("point:")) return c.point === f.slice(6);
    return c.group === f;
}

function showComments(f) {
    filter = f; shown = PAGE;
    $("s-comments").open = true;
    renderComments();
    $("s-comments").scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderComments() {
    if (!view) return;
    const cs = view.comments;
    const sides = (view.brief?.sides || []).map((s) => [`stance:${s.id}`, s.label]);
    const floods = (view.points || []).filter((p) => p.flood).map((p) => [`point:${p.id}`, `Flooded: ${p.kind === "term" ? p.terms[0] : clip(String(p.example || "").trim(), 24)}`]);
    const options = [["all", "All"], ["grouped", "In a group"], ...view.groups.map((g) => [g.id, g.id]), ...floods, ...sides, ...SENTIMENTS.map((s) => [s, s[0].toUpperCase() + s.slice(1)])];
    if (filter.startsWith("point:") && !floods.some(([k]) => k === filter)) options.push([filter, "This talking point"]);
    if (cs.some((c) => c.creator)) options.splice(2, 0, ["channel", "From the channel"]);
    if (filter.startsWith("acct:")) options.push([filter, filter.slice(5)]);
    $("filters").innerHTML = options.map(([k, label]) =>
        `<button type="button" data-f="${esc(k)}" class="${k === filter ? "on" : ""}">${esc(label)}<span class="n">${cs.filter((c) => matches(c, k)).length}</span></button>`).join("");
    const list = cs.filter((c) => matches(c, filter));
    $("comments-note").textContent = `${cs.length.toLocaleString()} comments with their tone and group. Filter to check the evidence yourself.`;
    $("comments").innerHTML = list.length ? list.slice(0, shown).map((c) => `
        <div class="comment ${c.group ? "in-group" : ""}" ${c.group ? `style="--gc:${gcolor(c.group)}"` : ""}>
            <div class="c-meta"><span class="who">${esc(c.account || "unknown")}</span><span>${esc(when(c.published_at))}</span>
                <a href="${esc(view.video.url)}&lc=${encodeURIComponent(c.id)}" target="_blank" rel="noopener">Open on YouTube</a></div>
            <div><p class="c-text">${esc(c.text)}</p>
                <div class="tags">${c.group ? `<span class="tag group">${esc(c.group)}</span>` : ""}${c.sentiment ? `<span class="tag ${esc(c.sentiment)}">${esc(c.sentiment)}</span>` : ""}${c.stance ? `<span class="tag">${esc(stanceName(view, c.stance))}</span>` : ""}${KIND_NAMES[c.kind] ? `<span class="tag">${esc(c.kind)}</span>` : ""}${ATTITUDE_TAGS[c.attitude] ? `<span class="tag">${esc(ATTITUDE_TAGS[c.attitude])}</span>` : ""}${c.point && (view.points || []).some((p) => p.id === c.point && p.flood) ? `<span class="tag alarm">flooded point</span>` : ""}${c.is_reply ? `<span class="tag">reply</span>` : ""}</div></div>
        </div>`).join("") : `<p class="subtle">No comments match.</p>`;
    $("more").classList.toggle("hidden", list.length <= shown);
}

$("filters").addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (b) { filter = b.dataset.f; shown = PAGE; renderComments(); }
});
$("more").addEventListener("click", () => { shown += PAGE; renderComments(); });

// ------------------------------------------------------------------ step navigation: highlight the section in view
(function stepnav() {
    if (!("IntersectionObserver" in window)) return;
    const links = Object.fromEntries([...document.querySelectorAll("#stepnav a")].map((a) => [a.getAttribute("href").slice(1), a]));
    const seen = new IntersectionObserver((entries) => {
        for (const e of entries) {
            if (e.isIntersecting) {
                Object.values(links).forEach((a) => a.classList.remove("on"));
                links[e.target.id]?.classList.add("on");
            }
        }
    }, { rootMargin: "-40% 0px -55% 0px" });
    Object.keys(links).forEach((id) => seen.observe($(id)));
})();

// ------------------------------------------------------------------ server settings
fetch("/api/settings").then((res) => res.json()).then((s) => {
    live = !!s.always_live;
    document.querySelector("label.fresh").classList.toggle("hidden", live);
}).catch(() => {});

// ------------------------------------------------------------------ a link like /?url=<video> opens that video's report
(function autostart() {
    const url = new URLSearchParams(location.search).get("url");
    if (url) { $("url").value = url; start(); }
})();
