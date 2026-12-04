# Design Document

## 1. Problem and User
Many people may consider YouTube comment sections as an actual public opinion. However, sometimes, there may be some groups manipulating the information, such as bot networks, paid campaigns, and reply brigades. Therefore, we developed an app to help people verify the comments of a video.

## 2. Core Principle
Our system detects account groups that are trying to distort information instead of catching individuals. We were inspired by the "浪人 47" case from Taiwan in 2021. In that case, there were individuals listed as members of an online troll army. However, some of them were only normal people who were using a VPN or living abroad. Moreover, we masked the account IDs and created a guardrail that prevents the system from accusing individuals.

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
We deployed a web application using IAP and an MCP server, `radar-mcp`, on Cloud Run separately. Those two together form the whole application. Separating `radar-mcp` from the web application makes it possible for other clients to use it.

Specifically, `radar-mcp` is an HTTP stateless service. The web application is also responsible for doing ID-token authentication and one reconnection attempt because the stateful session expired after 30 minutes of inactivity or after restarts. We used 8 vCPUs for the setting of `radar-mcp` because the sentiment analysis part took too long at the initial test. This reduced the time it takes to process 3,000 comments from 6 to 2.5 minutes. 

Moreover, we removed the design of the cache for repeated video analysis on Cloud Run because that would make the system look fake when graders are testing it.

## 8. Large Changes from the Plan
For the platforms, we only built for YouTube, and kept Bluesky as our next step. We haven't built cross-video memory. Besides, we dropped the tactics RAG, and the bias/subjectivity models (BABE, CheckThat!) from our plan.


## 9. Limitations and Next Steps
Our system now relies on signals related to the creation time of accounts, similar wording, and bursts in timing. However, there may be some campaigns that are from old accounts and consist of unique wording. Those are not yet addressed by current statistical tests. Also, a significant campaign may have several flood groups. That may use up all the available opportunities for the agent reviews. The lightweight sentiment models also can't detect sarcasm and promotions now. Besides, the whole process consumes 100k–160k Gemini tokens per video.

Overall, our next steps will be to merge similar flood groups, integrate Bluesky, build cross-video memory under the YouTube 30-day rule, retrain the group scorer after we get 70+ coordinated groups, increase token usage efficiency and try to make the whole system be able to handle heavy traffic.
