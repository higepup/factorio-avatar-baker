# factorio-avatar-baker

a Blender extension that turns any humanoid 3D avatar (VRChat, Resonite, VRM, MMD or a downloaded model) into a Factorio character skin mod built on skins-factored.

## Two documentation areas — respect the split

- **`design/`** — owned by the owner. Intent, flows, app logic, priorities.
  Read it to understand *what* and *why*. **Do not edit** without being asked;
  if code or a finding conflicts with it, say so and propose a change instead.
- **`docs/`** — owned by agents. Technical *how*: architecture, external API notes,
  build setup, decisions. Keep it accurate as part of every change.

## Working with docs/ (keep context small)

1. Start at `docs/INDEX.md` — one line per doc. Open only what the task needs.
2. When you change behaviour, structure, or a dependency: update the relevant doc
   in the same change. New doc → add one line to `docs/INDEX.md`.
3. A non-obvious technical choice (library, protocol, data format) gets a short
   record in `docs/decisions/` (see its README).
4. Docs describe the current state. No changelogs, no history — git has that.
5. Keep each doc focused and short; split rather than grow.

## Work comes from GitHub issues

Every change belongs to a GitHub issue in this repo: one issue, one branch, one PR
(`Closes #n`). Never implement an issue labelled `status: needs-design`. Delegate research,
docs sync and pre-PR review to the project subagents (local, not in the repo); implement in the main
session. Details: `docs/workflow.md`.

## No personal identifiers

This repo may move to another account. Never put the owner's username, email, name or
local paths in files, commit messages, branch names or PR titles. Refer to "this repo",
and to other repos by public URL. Commit as `factorio-avatar-baker <dev@factorio-avatar-baker.invalid>`
(repo-local config). Details: `docs/account-move.md`.

## Commits and PRs

No AI attribution: no `Co-Authored-By` trailer for an AI, no "Generated with ..." line in PRs, and no
branch named after a tool. Branches are `issue-<n>-short-name`. Write PR and issue text clean the first
time: GitHub keeps every earlier revision of an edited text visible.

## Cloud sessions

The local agent config (subagents, setup hook) is not in the repo, so a cloud session sets itself up:

1. Run `bash scripts/cloud-setup.sh` first (neutral git identity, ruff, pytest).
2. No project subagents: do research and the pre-PR review yourself, following
   `docs/workflow.md`.
3. Checks that need Blender's UI, Factorio or the owner's avatar files are `needs-local`:
   list them in your summary for the owner instead of claiming them done. Headless Blender 4.5
   may be installed for tests if the issue needs it.
4. Before pushing, search the diff and commit messages for personal names, usernames and
   local paths (Windows drive paths, home folders).
5. Push the branch and stop. Don't open a PR, comment, or create or edit issues on GitHub:
   whatever a cloud session makes there shows the agent service's app badge next to the owner's
   name. End with a summary instead (PR title, `Closes #n`, what changed, checks run,
   `needs-local` items); the local session opens the PR from it with `gh`.

## Code layout

The repo root is the extension package. Layout: [docs/architecture.md](docs/architecture.md).

## Checks before finishing

```
ruff check .
python -m pytest tests
```
