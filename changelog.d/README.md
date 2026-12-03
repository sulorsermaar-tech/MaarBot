# Changelog fragments

Every PR into `develop` adds **one new file** here, in the same PR as the code. Never edit
`CHANGELOG.md` by hand.

```
python tools/changelog.py new <type> <area> "<what changed, for a player or an admin>"
```

That writes `changelog.d/YYYY-MM-DD-<you>-<slug>.md`:

```
---
type: fix
area: relay
author: bullmuffin
refs: MaarHub docs/known-gaps/2026-11-17-relay-drops-party.md
---
Party rules no longer reset when the relay restarts. On the test box, not on prod.
```

- Types: `feat`, `fix`, `perf`, `refactor`, `docs`, `chore`, `security`, `ops`.
- `refs:` links a MaarHub decision or gap, an issue or another PR.
- Say only what was tested, and where.
- The `changelog` CI check fails a PR into `develop` that changes code without a new fragment.
  Label the PR `no-changelog` for a pure merge or revert.
- A release (`develop` into `main`) runs `python tools/changelog.py release <version>`, which folds
  every fragment into `CHANGELOG.md` and deletes the fragment files.
- Decisions, known gaps and plans stay in MaarHub, not here.
