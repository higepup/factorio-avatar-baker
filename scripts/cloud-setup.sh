#!/usr/bin/env bash
# Runs at session start (session-start hook). Only does work in cloud sessions, which run on Linux.
set -euo pipefail

[ "$(uname -s)" = "Linux" ] || exit 0

# Local agent files are never tracked (a fresh clone lacks them;
# it may only be read from the next session on)
:

# Neutral commit identity, so history carries no personal account (see docs/account-move.md).
git config user.name "factorio-avatar-baker"
git config user.email "dev@factorio-avatar-baker.invalid"

# Toolchain. Keep it idempotent: skip what is already installed.
# To put new binaries on PATH for the session:
#   (add them to PATH here)
command -v python3 >/dev/null || (sudo apt-get update && sudo apt-get install -y python3 python3-pip)
python3 -m pip install --user --quiet ruff pytest numpy

echo "factorio-avatar-baker cloud setup done"
