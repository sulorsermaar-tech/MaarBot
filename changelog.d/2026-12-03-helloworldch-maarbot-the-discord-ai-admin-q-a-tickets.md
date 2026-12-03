---
type: feat
area: bot
author: helloworldch
refs: MaarHub docs/decisions/2026-12-03-the-maarbot-repo-stays-public.md
---
MaarBot, the Discord AI admin (Q&A in chat rooms, tickets, moderation, knowledge panel on localhost:8787), is in git.
`deploy/install-task.ps1` installs it on a box as the SYSTEM task `MaarBot`. Generated knowledge (`knowledge/_web/`, `_discord/`) stays out of git.
