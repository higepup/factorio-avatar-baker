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
5. PR with `Closes #<n>` (template in `.github/`). Don't merge; the owner does (squash).

Something found along the way that's out of scope → new issue (or note it in the PR), not
an unrelated change in this PR.

## Subagents (`.claude/agents/`)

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
start (SessionStart hook in `.claude/settings.json`, only when `CLAUDE_CODE_REMOTE=true`),
sets the neutral commit identity and installs the toolchain. Cloud has no access to
Blender with a screen, Factorio, or private avatar files, so verify with automated tests there; live checks happen locally, tracked
by `needs-local`.
