# Workflow: issues, branches, agents

## Issues are the task list

All work is a GitHub issue in this repo. Labels:

| Label | Meaning for an agent |
|---|---|
| `status: ready` | May be picked up |
| `status: needs-design` | **Do not implement.** Owner decides first (in `design/`) |
| `status: blocked` | Wait; the issue says on what |
| `needs-local` | Needs a check a cloud session can't do (Blender with a screen, Factorio, or private avatar files); say so in the PR |
| `type: *` | bug / feature / task / research / docs |
| `area: *` | contract, rig, motion, render, output, ui |

A `type: research` issue ends with findings in `docs/`, not code.

**Area labels mean "can run in parallel".** Each issue has exactly one `area:`. Issues in
different areas touch different packages and can be worked on at the same time; issues in the
same area go one after another. The order between areas is in
[architecture.md](architecture.md#areas-and-what-blocks-what) (`contract` first, `ui` last).
A specific wait between two issues uses GitHub's "blocked by" link plus `status: blocked`.

## One issue → one branch → one PR

1. Read the issue (`gh issue view <n>`, or from the session prompt if `gh` isn't available)
   and its linked `design/` file.
2. Branch `issue-<n>-short-name` from `main`.
3. Implement. Domain or external-API unknowns → `researcher` subagent.
4. `docs-keeper` subagent, then `reviewer` subagent; fix what the reviewer finds.
5. PR with `Closes #<n>` (template in `.github/`), opened from the owner's machine with
   `gh pr create`, never through an app (an app's badge shows next to the owner's name and
   can't be removed). Write the text clean the first time: edits keep old revisions visible.
   Don't merge until the owner says so.

## Merging: locally, never on GitHub

GitHub's merge button and `gh pr merge` author the squash commit as the GitHub account that
merges, which leaks it into history. Merge locally as the neutral identity instead:

```
git switch main && git pull --ff-only
git merge --squash <branch>
git commit -m "<PR title> (#<pr>)" -m "Closes #<issue>"   # neutral identity, repo-local config
bash scripts/check-identity.sh                           # must exit 0
git push origin main
gh pr close <pr> --comment "Squash-merged in <sha>"
git push origin --delete <branch> && git branch -D <branch>
```

Something found along the way that's out of scope → new issue (or note it in the PR), not
an unrelated change in this PR.

## Subagents (local, not in the repo)

| Agent | Use it to |
|---|---|
| `researcher` | Answer "how does the Blender Python API and extension platform, humanoid rigs and animation retargeting, 3D model formats (FBX, glTF/VRM, PMX), and Factorio modding (character prototypes, skins-factored) do X" without bloating the main context |
| `issue-planner` | Turn a `design/` feature into issue drafts (owner reviews before they're created) |
| `docs-keeper` | Sync `docs/` with the branch's changes |
| `reviewer` | Check the branch against the issue, `design/` and AGENTS.md before the PR |

Run independent research questions as parallel subagents. Implementation stays in the
main session: it needs the full picture.

## Cloud sessions

Cloud sessions run on Linux from the GitHub repo. `scripts/cloud-setup.sh` runs at session
start (a session-start hook in the local agent config; it only acts on Linux),
sets the neutral commit identity and installs the toolchain. Cloud has no access to
Blender with a screen, Factorio, or private avatar files, so verify with automated tests there; live checks happen locally, tracked
by `needs-local`.
Cloud sessions push their branch and stop: no PRs, comments or issue edits on GitHub, since
everything they create there carries the agent service's app badge. They end with a summary
(PR title, `Closes #n`, changes, checks, `needs-local` items); the local session opens the PR.
Cloud sessions must not commit local agent files (instructions, agent config): the identity
check only catches them where `.git/info/exclude` lists them, which is the owner's machine.
