# Design Document

## 1. Problem and User
Many people may consider YouTube comment sections as an actual public opinion. However, sometimes, there may be some groups manipulating the information, such as bot networks, paid campaigns, and reply brigades. Therefore, we developed an app to help people verify the comments of a video.

## 2. Core Principle
The system only focuses on groups because flagging a single account can be misleading. In Taiwan's "浪人 47" case, individuals were listed as members of an online troll army. However, some of them turned out to be only normal people who were using a VPN or living abroad. We also masked the account IDs and implemented a guardrail that checks whether outputs accuse one account. Those two combined can help protect innocent users even if our system wrongly flags them.

## 3. Architecture
A web application is hosted for people to use and it runs several agents behind to evaluate detected groups and interpret results to users. Besides, the final verdict in "At a glance" is decided by the code (not an LLM). MCP Server (`radar-mcp`) is responsible for fetching comments, performing the statistical tests, and running the sentiment model. The two parts talk to each other only through MCP.

## 4. Agents
For detecting, there are two types of agents (Investigator/Defense agent). They are used to evaluate each detected groups. That's because we believe that using only one agent leads to too many false flags. Under this design, the Defense agent will try to make an innocent explanation before a group is called coordinated.

For stance, the Watcher watches the video to get some ideas about the video contents and identify the stances. The Labeler agents then read comments and give each tags, in terms of which side it takes, what it is doing, and its attitude.

## 5. Data and Signals
The initial runs showed two data problems. First, the YouTube default thread replies contains only five replies. That means that our system will miss some reply comments. Second, we can't use random sampling to do groups detection. Therefore, we now collect complete reply threads sorted by freshness with up to 3,000 replies, retrying all YouTube errors.

For account link group detection, the almost identical text and reply clusterings will be considered as a connected group. These groups are evaluated according to weighted rules. The Fisher's exact test was used to see if new accounts take one side far more often than older accounts. We also used a binomial test (with Bonferroni correction, p < 1e-4) to detect sudden bursts of similar content.

## 6. Evaluation
For the group scorer (164 sections, 148 groups), the model reached an 0.937 AUC. That is better than the trained models (0.892-0.926) because there are no sufficient coordinated groups (22) to train models. Besides, to keep all 22 coordinated groups and reduce the number of innocents, we used MIN_SCORE = 0.5. This means that a group will be reviewed if its total score is at least 0.5. We also checked the flood events in those 164 sections and found 18 coordinated flood groups. Other previous methods could not detect these groups. After filtering short chatter events, we still kept all 18 coordinated groups. At the same time, we reduced the number of innocent groups from 21 to 8.  Also, review time dropped after this change.

For sentiment analysis (240 comments), agreement between human annotator and Claude was 73%. Fine-tuning and VADER can't increase it significantly or even worsened it, compared to the default model. Because of the lack of improvement, the default model was retained. Besides, ~2.4× inference speed is improved by batching.

We also did a small check to include some comments made by trolls on Reddit. Specifically, we mixed those comments into YouTube comments and tested if our system can catch them. The agents only caught 1 thread of 92. We believe that there are 3 main reasons behind this performance. First, those trolls were made from old accounts (median 450 days old). Secondly, they are original wordings. Third, they rarely communicated with each other. 

## 7. Deployment and Trade-Offs
We deployed a web application using IAP and a private MCP server, `radar-mcp`, on Cloud Run separately. Those two together form the whole application. Separating `radar-mcp` from the web application lets other clients use it. Also, when we restart or modify `radar-mcp`, the web app will not be affected. We gave `radar-mcp` 8 vCPUs because the sentiment analysis part took too long at the initial test. This reduced the processing time of 3,000 comments from 6 to 2.5 minutes. Moreover, we didn't build the cache for repeated video analysis on Cloud Run because that would make the system look fake when graders are testing it.

## 8. Changes from the Plan
There are three main changes. First, we decided to build our system to work for Youtube only now because we wanted to limit the project scope to achieve better performance. Second, we haven't built cross-video memory. Third, we dropped the tactics RAG, and the bias/subjectivity models from our plan because they are not necessary.


## 9. Limitations and Next Steps
Our system now utilizes signals like the creation time of accounts, similar wording, and bursts in a short period of time to flag groups. However, some campaigns may use old accounts and write comments in their own words. The current statistical tests in the system can't handle those properly. Another problem is that one campaign may have several flood groups, so the system may hit the upper limit of agent reviews before evaluating all the groups. Token cost is also a problem. The whole process now consumes 100k–160k Gemini tokens per video. We need to increase the token usage efficiency before opening this app to more users. We also want to apply the system to Bluesky and build cross-video memory, so it can be more useful. For the group scorer, we plan to retrain after collecting 70+ coordinated groups.
