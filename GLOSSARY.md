# Comment Radar

Finds groups of accounts that act together in one post's comment section, and reports them with evidence.

## Language

### What we read

**Thread**:
All the comments and replies under one post (for now, one YouTube video), with the commenters' public profiles.
_Avoid_: Comment section (in code), video

**Comment**:
One top-level comment or reply in a thread.

**Account**:
The profile behind a comment (on YouTube, a channel). Shown only as a masked id.
_Avoid_: User, commenter (in code), author

**Masked id**:
A stable stand-in for an account (`acct_1a2b3c`), so groups can be described without naming anyone.

**New account**:
An account under 180 days old when it commented. Its comments are all stance-labelled.
_Avoid_: Fake account, bot (we can't know that)

**Established account**:
Any other account. A random sample of their comments is stance-labelled, as the baseline.

**Message**:
What the video wants viewers to believe or take away, in one sentence; for plain news, the main point it reports. From the Watcher.
_Avoid_: Claim (a claim is one of several things the video says)

**Side**:
One position commenters take on what the video says (e.g. "The reinstatement is market manipulation"). Each video gets 2 to 4, from the Watcher.

**Relation**:
How a side stands to the video's message: with the video, against it, or elsewhere (a position on a different question). Off topic and promotion count as elsewhere; no side has none.

**Stance**:
The side one comment takes, or off topic, promotion, or no side.

**Kind**:
What one comment does besides taking a side: a question, a request to the creator, a complaint about the video itself, praise, a joke, or other. Given with its stance, to the same comments.

**Attitude**:
How one comment treats the video's message, whatever its side: agrees, disagrees, mocks it, or doesn't engage it. Given with its stance, to the same comments.

**Creator**:
The account that posted the video (on YouTube, its channel). Left out of stances, groups and top comments; the page shows its comments apart.
_Avoid_: Owner, uploader

**Top comments**:
The most-liked top-level comments by viewers that we read. Not YouTube's own "Top comments" order, which also weighs replies and recency, and the API doesn't say which comment is pinned.

### What we find

**Pushed side**:
A side new accounts take far more often than established accounts (a statistical test), which can mean opinion steering.

**Steering group**:
The new accounts pushing a pushed side, outside other groups. A candidate group like any other.

**Overall split**:
The estimated share of all commenters taking each stance: new and established accounts' shares, weighted by how many of each commented.

**Pivot**:
A comment that rejects or mocks the video's message while pushing another subject ("not A, look at B").

**Talking point**:
Something at least 5 accounts say alike in one thread: nearly the same words, or the same word (a name, app, coin or slogan) written within a short stretch of time. Found over every comment, not only labelled ones. Real viewers repeat popular lines too, so a talking point alone means nothing.
_Avoid_: Narrative, campaign

**Flood**:
A talking point whose accounts first said it far more bunched in time, or are far more often new accounts, than the thread as a whole (a statistical test). Its accounts outside other groups form a **flood group**, a candidate group the agents always review.
_Avoid_: Spam wave, bot attack


**Candidate group**:
Accounts in one thread linked by direct evidence that they act together. A candidate, not a conclusion.
_Avoid_: Bot network, troll farm, fake accounts

**Link**:
Direct evidence between two accounts: their comments are near-copies, or young accounts crowd one stretch of a reply thread more than chance allows.

**Signal**:
A measured property of a candidate group (text similarity, burst, young accounts, creation cluster, same thread, sentiment uniformity), each a share from 0 to 1.

**Signal score**:
The 0-to-1 score the statistics give a candidate group, before any agent reviews it.

**Baseline**:
The same rates measured over the whole thread, so a group's signals can be judged against what is normal there.

**Organic comments**:
Comments not written by any candidate group.
_Avoid_: Real comments, genuine comments

### What we conclude

**Finding**:
The Investigator's case that a candidate group acts together, with evidence and a confidence.

**Defense**:
The strongest innocent explanation for a candidate group, and a verdict on it: keep, downgrade or dismiss.

**Held up**:
A candidate group the Defense kept or downgraded. Only these count toward the verdict and get flagged on the page.

**Confidence**:
How sure we are, after the Defense, that a group acts together.
_Avoid_: Probability (it is a judgement, not a calibrated probability)

**Verdict**:
The thread-level answer: coordinated activity found, possible coordination, or no clear coordination.
