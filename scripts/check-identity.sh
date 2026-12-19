#!/usr/bin/env bash
# Fails (exit 1) when any commit on any ref is authored or committed by someone other than
# the neutral identity, or when a personal string appears in history or files.
#
# Patterns come from .identity-patterns (gitignored, one per line) or from arguments,
# so the strings being hidden are never committed themselves.
#
#   bash scripts/check-identity.sh            # uses .identity-patterns
#   bash scripts/check-identity.sh name mail  # ad hoc
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"

neutral='factorio-avatar-baker <dev@factorio-avatar-baker.invalid>'

patterns=("$@")
if [ ${#patterns[@]} -eq 0 ] && [ -f .identity-patterns ]; then
  mapfile -t patterns < <(grep -v '^\s*\(#\|$\)' .identity-patterns)
fi

found=0

echo "== Authors and committers in history (all refs)"
git log --all --format='%an <%ae>%n%cn <%ce>' | sort | uniq -c | sort -rn

# awk instead of grep -iF: Git Bash's grep aborts on -iF.
bad=$(git log --all --format='%h author: %an <%ae>%n%h committer: %cn <%ce>' \
        | N="$neutral" awk '{ id = $0; sub(/^[^ ]+ [a-z]+: /, "", id); if (id != ENVIRON["N"]) print }')
if [ -n "$bad" ]; then
  found=1
  echo; echo "== Commits not made as the neutral identity ($neutral):"
  echo "$bad"
fi

# Local agent files must never be tracked (they are kept out via .git/info/exclude, not .gitignore).
exclude=$(git rev-parse --git-path info/exclude)
tracked=""
[ -s "$exclude" ] && tracked=$(git ls-files -ci --exclude-from="$exclude")
if [ -n "$tracked" ]; then
  found=1
  echo; echo "== Local agent files are tracked (git rm --cached them; they belong in .git/info/exclude):"
  echo "$tracked"
fi

if [ ${#patterns[@]} -eq 0 ]; then
  echo; echo "(no patterns: create .identity-patterns to search contents)"
fi

for p in "${patterns[@]}"; do
  echo; echo "== pattern ${#p} chars"
  hits=$(git log --all --format='%h %an <%ae> | %cn <%ce>' \
          | P="$p" awk 'index(tolower($0), tolower(ENVIRON["P"]))')
  msg=$(git log --all -i --grep="$p" -F --format='%h message: %s')
  files=$(git grep -I -i -l -F -- "$p" $(git rev-list --all) 2>/dev/null | cut -d: -f2- | sort -u)
  [ -n "$hits$msg$files" ] && found=1
  [ -n "$hits" ]  && echo "in commit metadata:" && echo "$hits"
  [ -n "$msg" ]   && echo "in commit messages:" && echo "$msg"
  [ -n "$files" ] && echo "in file contents (any revision):" && echo "$files"
  [ -z "$hits$msg$files" ] && echo "clean"
done

echo
if [ $found -eq 0 ]; then echo "OK: identity check passed"; else echo "FAIL: identity check found problems"; fi
exit $found
