---
name: ws-output
description: How to hand a file or a screenshot to a person, and what the outbox directory is for.
triggers:
- скріншот
- screenshot
- вихідна тека
- outbox
- output
- віддати файл
- показати файл
---

# ws-output

## The outbox is for what a person must see

A file in `outbox` goes to a person's chat. So what belongs there is **the artefact of a decision**: a diff that
needs approval, a snapshot of a breakage, a report too large for a message. What does not belong: your own
delivery checks, trial pictures, files "to make sure it works". On 08-22, two of four sent files were exactly
that — a snapshot of `example.com` and the text "Checking document delivery".

And with every file, **a sentence in the message**: what it is and what to do with it.

```
Put `plan-fix.diff` in the outbox — it is the difference between the plan in master and the corrected one.
Look and tell me whether it is right; if it is, I will commit.
```

A file without that sentence shifts the work onto whoever receives it: to learn whether it matters they have to
open it. An empty file is not sent at all — Telegram will not take it.

## How to hand a file or a screenshot to the user

They do not see the sandbox: a file you created does not exist for them until it arrives in the chat.

* put a copy into `~/.openhands/outbox/` — the bridge sends it to the topic itself (images as photos, the rest as
  documents) and moves it into `outbox/sent/`, so every file goes out once;
* the file name becomes the caption: `diff-tariff-controller.txt`, not `out.txt`;
* a screenshot of a page is the same: take it with the browser, save the PNG into the outbox, and the person
  sees it;
* Telegram's limit is 50 MB; anything larger, leave on disk and give the path.

Files sent to you land in `~/.openhands/inbox/`, and the path arrives in the message text.
