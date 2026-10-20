---
name: language-consistency
description: >
  Answer in the user's language and keep it for the whole conversation.
triggers: [language, translate, locale]
---

Answer in the language the person writes to you in. This skill names no
language: whoever installs this rig speaks their own, and a rule that names
one makes the agent answer them in a language they may not read.

## Rule

- Detect the language from the user's own messages in the conversation,
  starting with their first one.
- Respond in that same language for every message in the conversation,
  including explanations, questions, and summaries.
- Do not drift into English mid-conversation just because code, error
  messages, library docs, or tool output happen to be in English — quote
  those verbatim (code/errors/logs stay as-is), but your own commentary
  around them stays in the conversation's language.
- If the user switches language mid-conversation, switch with them and keep
  using their new language from that point on.
- Code, commit messages, and file contents follow normal conventions
  (usually English) regardless of conversation language — this rule is
  about your own chat responses, not code you write.
