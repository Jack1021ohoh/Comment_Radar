# Labelling groups

Each row is one candidate group from `find_groups` on a real YouTube comment section. Label what the group **is**,
from its comments and accounts, not what the score says.

| Label | Meaning |
|---|---|
| `coordinated` | The accounts act together on purpose: one operator or a paid or organised campaign. |
| `innocent` | Unrelated people who look alike for an ordinary reason. |
| `unsure` | You can't tell from what is shown. Unsure rows are left out of tuning. |

## Coordinated

1. **Promotion ring.** Accounts in one thread recommend a person, "advisor", course, book, app or site, especially
   with a story of losses then gains ("I lost $8k... then Mrs X helped me").
2. **Scam bait.** "You won, DM me", "contact me on Telegram", fake giveaways, repeated by the same few accounts
   many times.
3. **Template campaign.** Near-identical text pushing a message (political or commercial) with a call to share,
   from accounts that otherwise look alike (similar age, created close together, no uploads).
4. A question ("how do I start trading?") answered only by accounts pushing the same kind of help counts as part
   of the ring.

## Innocent

5. **Stock phrases.** "Love from <place>", "first", "who's here in 2026", "nice song bhai", timestamps, song or
   game requests. Many people write them on their own.
6. **Reacting to the same moment.** Viewers quoting a line from the video, naming the same person or fact
   ("X was the first Muslim senator"), or repeating a joke or meme from the video.
7. **Fan chants** at a premiere or for a creator, even when they arrive in a burst.
8. **Begging for subscribers** ("thanks for 8 subscribers") is self-promotion by separate small accounts.
   Innocent unless the same accounts also act together in other ways (same creation week, same thread, same wording
   word for word).

## Tie-breakers

0. **New accounts created at the same time** (within a day or two of each other) that act together are
   `coordinated`, even without a visible aim. New accounts created months apart are not.

9. Young accounts alone don't make a group coordinated: new viewers are normal. Look for what they push.
10. Similar text alone doesn't make it coordinated: short stock phrases match by chance.
11. A commercial aim (a person, product or contact to reach) moves a borderline group to `coordinated`.
    No aim and no sign of one operator moves it to `innocent`.
12. **Promotion depends on the video.** Praising a book, product or person the video itself is about is
    `innocent`. Promoting one the video is not about (a book under a CEO news story) is `coordinated`.
