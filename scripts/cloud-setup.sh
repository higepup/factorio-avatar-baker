#!/usr/bin/env bash
# Runs at session start (session-start hook). Only does work in cloud sessions, which run on Linux.
set -euo pipefail

[ "$(uname -s)" = "Linux" ] || exit 0

# Local agent files are never tracked (a fresh clone lacks them;
# it may only be read from the next session on)
:
# Keep it (and other local agent files) untracked without touching .gitignore: list them in the
# repo-local exclude file, as on the owner's machine.
exclude=$(git rev-parse --git-path info/exclude)
mkdir -p "$(dirname "$exclude")"
touch "$exclude"
for entry in; do
  grep -qxF -- "$entry" "$exclude" || echo "$entry" >> "$exclude"
done

# Neutral commit identity, so history carries no personal account (see docs/account-move.md).
git config user.name "factorio-avatar-baker"
git config user.email "dev@factorio-avatar-baker.invalid"

# Toolchain. Keep it idempotent: skip what is already installed.
# To put new binaries on PATH for the session:
#   (add them to PATH here)
command -v python3 >/dev/null || (sudo apt-get update && sudo apt-get install -y python3 python3-pip)
python3 -m pip install --user --quiet ruff pytest numpy lupa

echo "factorio-avatar-baker cloud setup done"
