---
id: rig-bridge-2026-10-31-an-owners-press-waits-for-the-bridges-whole-pass
project: free-llm-studio
status: proposed
priority: P1
evidence:
  - "2026-10-31 20:30 (CT 109 clock): four merges posted from the panel (/api/decide). Results: cdec7488 merged 20:34, 52af3422 20:38, a5657902 taken 20:40, ced26954 still waiting at 20:42 - one decision per bridge pass, 4-8 min each; the first one an owner presses after a batch waits behind all the others."
  - "The bridge log between them is the whole supervision pass (auto-merge pass 6-20 s, watcher passes, webhook batches): the decision mailbox (`decide.take_reviews` / mailbox pass) is one step of the long loop."
  - "Owner, 2026-10-31: 'the rooms do not react to my actions' - part of it was the refusals (fixed in f52d4937), part is this wait: a press shows nothing for minutes."
acceptance: "An owner's decision (merge, fix, continue, park, overrule) starts within 10 s of the press: the mailbox is served by its own worker (or the loop serves it between every step), decisions of different projects run in parallel and those of one project in order; the card shows 'taken' at once and the result when it lands; a test posts 4 decisions on 2 projects and sees both projects start before either finishes."
---

# An owner's press waits for the bridge's whole pass

The panel answers the press at once, but the bridge takes one decision per pass of its supervision loop, so a batch of presses lands
4-8 minutes apart and the card looks dead meanwhile. Serve the owner's decisions out of band: a worker that waits on the mailbox (inotify or
a short poll), one lane per project (merges of one project stay serial: the squashed merge rebuilds on a moved base anyway), and a card
state 'taken' the moment the worker picks the decision up.
