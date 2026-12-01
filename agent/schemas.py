"""What each agent must return. The page and the run record read these fields, so changing one means
changing static/app.js too."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Pattern = Literal["opinion_steering", "talking_point_flood", "promotion_reply_chain", "copy_paste_campaign",
                  "coordinated_burst", "new_account_cluster", "unclear"]
Purpose = Literal["steer_opinion", "promote_or_scam", "harass", "boost_engagement", "unclear"]
# What a comment does besides its side (radar_mcp/signals.KINDS). A plain string in StanceLabel, checked in code,
# so one odd label doesn't fail a whole batch.
KINDS = ("question", "request", "complaint", "praise", "joke", "other")
# How a comment treats the video's message (radar_mcp/signals.ATTITUDES), whatever its side. Checked in code too.
ATTITUDES = ("agree", "disagree", "mock", "none")
# How a side stands to the video's message (radar_mcp/signals.RELATIONS).
Relation = Literal["with_video", "against_video", "elsewhere"]


class Finding(BaseModel):
    """An Investigator's case that one candidate group acts together."""

    group_id: str
    pattern: Pattern = Field(description="The behaviour that best fits the evidence")
    headline: str = Field(description="One sentence on what the group did, about the group as a whole")
    evidence: list[str] = Field(description="2 to 5 facts from the tools, each with its number")
    purpose: Purpose = Field(description="steer_opinion: push a side of the video's subject or derail it; promote_or_scam: "
                                         "sell or lure people somewhere; harass: attack a person or group; boost_engagement: "
                                         "lift comments or the video itself; unclear")
    likely_purpose: str = Field(description="What the group seems to want, in a few words, e.g. 'make the deal look corrupt'")
    confidence: float = Field(description="0 to 1: how sure you are these accounts act together")
    viewer_warning: str = Field(description="Only for purpose promote_or_scam: one or two plain sentences telling an "
                                            "ordinary viewer what the pitch is and what not to do. Empty for any other group.")


class Defense(BaseModel):
    """The Defense's best innocent reading of the same group, and whether it holds up."""

    group_id: str
    innocent_explanation: str = Field(description="The strongest innocent reading of the evidence")
    holds_up: bool = Field(description="True if the innocent reading explains the evidence as well as coordination does")
    verdict: Literal["keep", "downgrade", "dismiss"]
    confidence: float = Field(description="0 to 1: the group's confidence after your review")
    reason: str = Field(description="One or two sentences on why, citing numbers")


class Side(BaseModel):
    id: str = Field(description='"S1", "S2", ... in order')
    label: str = Field(description="The position in at most 8 words, as a commenter would hold it")
    description: str = Field(description="One sentence: what a comment on this side says")
    relation: Relation = Field(description="with_video: agrees with or repeats the video's message; against_video: "
                                           "rejects or attacks it; elsewhere: a position on a different question")


class VideoBrief(BaseModel):
    """What the video shows and says, and the sides its viewers take."""

    summary: str = Field(description="2 or 3 sentences: what the video shows and says")
    message: str = Field(description="One sentence: what the video wants viewers to believe or take away. For plain "
                                     "news, the main point it reports")
    claims: list[str] = Field(description="The video's 2 to 5 main claims or pieces of news")
    sides: list[Side] = Field(description="2 to 4 positions commenters take on the video's subject, together "
                                          "covering most opinions in the sample; not 'neutral' or 'off topic'")


class StanceLabel(BaseModel):
    n: int = Field(description="The comment's number in the list")
    stance: str = Field(description="A side id (S1, S2, ...), or off_topic, promotion or neutral")
    kind: str = Field(description="What the comment does: question, request, complaint, praise, joke or other")
    attitude: str = Field(description="How it treats the video's message: agree, disagree, mock or none")


class StanceLabels(BaseModel):
    labels: list[StanceLabel]


class Summary(BaseModel):
    headline: str = Field(description="One sentence answer: is there coordinated activity in this comment section?")
    summary: str = Field(description="Two or three sentences for a journalist, about groups, never individuals")
    questions: list[str] = Field(description="3 short follow-up questions a reader might ask about this comment "
                                             "section, specific to this video, that searching its comments can answer")
