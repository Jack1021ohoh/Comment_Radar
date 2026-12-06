# Design Document

## 1. User story
As a YouTube user, I want to check whether comments under a video show people's real opinions so that I can know how much I should believe the discussion.

Many people may consider YouTube comment sections as an actual public opinion. However, sometimes, there may be some groups manipulating the information, such as bot networks, paid campaigns, and reply brigades. Therefore, we developed an app to help people verify the comments of a video.

## 2. Design

The system reads the YouTube video, its comments, and the accounts' public profile information to analyze the discussion. The agents can use read-only tools in MCP. After that, it produces a report that users can download as a PDF file. The following are the details.

![Comment Radar architecture](docs/images/architecture.png)

A web application is hosted for people to use and it runs several agents behind to evaluate detected groups and interpret results for users. Besides, the final verdict in "At a glance" is decided by the code (not an LLM). The MCP Server (`radar-mcp`) is responsible for fetching comments, performing the statistical tests, and running the sentiment model. The two parts talk to each other only through MCP.

For detecting, there are two types of agents (Investigator/Defense agent). They are used to evaluate each detected group. That's because we believe that using only one agent leads to too many false flags. Under this design, the Defense agent will try to make an innocent explanation before a group is called coordinated.

For stance, the Watcher watches the video to get some ideas about the video contents and identify the stances. The Labeler agents then read comments and give each tags, in terms of which side it takes, what it is doing, and its attitude.

The initial runs showed two data problems. First, the YouTube default thread replies contain only five replies. That means that our system will miss some reply comments. Second, we can't use random sampling to do groups detection. Therefore, we now collect complete reply threads sorted by freshness with up to 3,000 comments.

For account link group detection, the almost identical text and reply clusterings will be considered as a connected group. These groups are evaluated according to weighted rules. The Fisher's exact test was used to see if new accounts take one side far more often than older accounts. We also used a binomial test (with Bonferroni correction, p < 1e-4) to detect sudden bursts of similar content.

## 3. Evaluation

We collected some examples from YouTube and stored them in our local cache. Next, we prompted Claude to follow our criteria to label them. We also checked how well the labels align with humans. Those examples help us test how well our system actually performs. Specifically, we check whether our system misses campaigns or flags innocent comments. 

For the overall performance, our system caught a group doing trading promotions in Jensen Huang's video. Besides, it didn't flag any innocent groups in Jubilee's video.

For the group scorer (164 sections, 148 groups), the model reached a 0.937 AUC. That is better than the trained models (0.892-0.926) because there are no sufficient coordinated groups (22) to train models. Besides, to keep all 22 coordinated groups and reduce the number of innocents, we used MIN_SCORE = 0.5. This means that a group will be reviewed if its total score is at least 0.5. We also checked the flood events in those 164 sections and found 18 coordinated flood groups. Other previous methods could not detect these groups. After filtering short chatter events, we still kept all 18 coordinated groups. At the same time, we reduced the number of innocent groups from 21 to 8. Also, review time dropped after this change.

For sentiment analysis (240 comments), fine-tuning and VADER can't increase it significantly or even worsened it, compared to the default model. Because of the lack of improvement, the default model was retained.

## 4. Token cost

A full video analysis uses about 100000–160000 tokens. We are using Gemini 3.6 Flash and Gemini 3.5 Flash-Lite, so it costs about $0.09–$0.14. This price doesn't include GCP hosting costs.

## 5. Metrics

At scale, we would track our system's performance in terms of the following:

- How many wrongly flagged groups and missed campaigns
- Accuracy of sentiment and stance
- How many candidate groups are reviewed or skipped
- Time, token usage, cost per run
- How many agent reviews failed
- How many service errors occur
- YouTube quota usage per day

The above can let us know if our system is healthy. We would also regularly check by hand whether users get useful information.

## 6. Risks

We know our system may flag innocent accounts. Therefore, our system focuses only on groups and we hide all account IDs before sending comments to agents. There is a guardrail blocking outputs that accuse a single account. We also set MIN_SCORE to 0.5. The number of innocent groups decreased from 111 to 38 after that. These reduce the risk of harming people, though our system can still flag a group by mistake.

Our system may not be able to detect sophisticated campaigns. We did a small check to include some comments made by trolls on Reddit. Specifically, we mixed those comments into YouTube comments and tested if our system can catch them. Our system only caught 1 thread of 92. We believe that there are 3 main reasons behind this performance. First, those trolls were made from old accounts (median 450 days old). Secondly, they used original wordings. Third, they rarely communicated with each other.

When a campaign creates multiple flood groups, the system hits the agent review cap and skips some groups. The whole process consumes too many Gemini tokens per video. We need to increase the token usage efficiency before opening this app to more users.