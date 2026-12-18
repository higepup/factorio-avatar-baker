#!/usr/bin/env bash
# Runs at session start (SessionStart hook). Only does work in Claude cloud sessions.
set -euo pipefail

[ "${CLAUDE_CODE_REMOTE:-}" = "true" ] || exit 0

# CLAUDE.md is never tracked: recreate the local one-liner that imports AGENTS.md (a fresh clone lacks it;
# it may only be read from the next session on)
[ -f CLAUDE.md ] || echo '@AGENTS.md' > CLAUDE.md
# Keep it (and other local agent files) untracked without touching .gitignore: list them in the
# repo-local exclude file, as on the owner's machine.
exclude=$(git rev-parse --git-path info/exclude)
mkdir -p "$(dirname "$exclude")"
touch "$exclude"
for entry in CLAUDE.md CLAUDE.local.md .claude/; do
  grep -qxF -- "$entry" "$exclude" || echo "$entry" >> "$exclude"
done

# Neutral commit identity, so history carries no personal account (see docs/account-move.md).
git config user.name "factorio-avatar-baker"
git config user.email "dev@factorio-avatar-baker.invalid"

# Toolchain. Keep it idempotent: skip what is already installed.
# To put new binaries on PATH for the session:
#   [ -n "${CLAUDE_ENV_FILE:-}" ] && echo 'export PATH="<dir>:$PATH"' >> "$CLAUDE_ENV_FILE"
command -v python3 >/dev/null || (sudo apt-get update && sudo apt-get install -y python3 python3-pip)
python3 -m pip install --user --quiet ruff pytest numpy lupa

echo "factorio-avatar-baker cloud setup done"
