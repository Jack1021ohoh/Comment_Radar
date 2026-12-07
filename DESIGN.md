# Design Document

## 1. User story
As a YouTube user, I want to check whether comments under a video show people's real opinions so that I can know how much I should believe the discussion.

Many people may consider YouTube comment sections as an actual public opinion. However, sometimes, there may be some groups manipulating the information, such as bot networks, paid campaigns, and reply brigades. Therefore, we developed an app to help people verify the comments of a video.

## 2. Design

The system reads the YouTube video, its comments, and the accounts' public profile information to analyze the discussion. The agents can use read-only tools in MCP. After that, it produces a report that users can download as a PDF file. The report includes the main findings, the verdict, top comments, the detected groups, commenters' stance, and tone of comments. The following are the details.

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

A full video analysis uses about 100k–160k tokens. We are using Gemini 3.6 Flash and Gemini 3.5 Flash-Lite, so each video costs about $0.09 to $0.14. This estimated price doesn't include our GCP hosting costs.

## 5. Metrics

In this section, we want to know how many groups are wrongly flagged, how many campaigns are missed, and the accuracy of sentiment and stance. Besides, we would check how many candidate groups are reviewed or skipped, and record the time, token usage, and cost per run. We also design a metric to track how many agent reviews failed, how many service errors occur, and YouTube quota usage per day. Lastly, we would regularly check by hand whether users get useful information.

## 6. Risks

Knowing that our system may still detect innocent accounts, we only focus on groups and hide all account ID before sending comments to agents. We also make sure our code doesn't accuse any single account when checking the output, we set MIN_SCORE to 0.5 to cut innocent groups from 111 to 38, though our system can still flag a whole group by mistake.
The system can also miss some campaigns. We did a small check by mixing some comments made by trolls on Reddit into YouTube comments to test if our system can catch them. They only caught 1 thread of 92. We believe that there are some reasons for this. Mostly because those accounts were too old and used original wording.
When a campaign creates multiple flood groups, the system hits the agent review cap and skips some groups. Running multiple agents also takes too many tokens per video right now, so we need to improve the token usage efficiency before opening this tool to more users.
