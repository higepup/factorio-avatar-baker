#!/usr/bin/env bash
# Runs at session start (session-start hook). Only does work in cloud sessions, which run on Linux;
# the owner's machine is Windows, where it exits at once.
set -euo pipefail

[ "$(uname -s)" = "Linux" ] || exit 0

# Neutral commit identity, so history carries no personal account (see docs/account-move.md).
git config user.name "factorio-avatar-baker"
git config user.email "dev@factorio-avatar-baker.invalid"

# Toolchain. Keep it idempotent: skip what is already installed.
command -v python3 >/dev/null || (sudo apt-get update && sudo apt-get install -y python3 python3-pip)
python3 -m pip install --user --quiet ruff pytest numpy lupa

echo "factorio-avatar-baker cloud setup done"
