#!/usr/bin/env bash
# Lists every identity in git history and searches history + files for personal strings.
#
# Patterns come from .identity-patterns (gitignored, one per line) or from arguments,
# so the strings being hidden are never committed themselves.
#
#   bash scripts/check-identity.sh            # uses .identity-patterns
#   bash scripts/check-identity.sh name mail  # ad hoc
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"

patterns=("$@")
if [ ${#patterns[@]} -eq 0 ] && [ -f .identity-patterns ]; then
  mapfile -t patterns < <(grep -v '^\s*\(#\|$\)' .identity-patterns)
fi

echo "== Authors and committers in history (all branches)"
git log --all --format='%an <%ae>%n%cn <%ce>' | sort | uniq -c | sort -rn

[ ${#patterns[@]} -eq 0 ] && { echo; echo "(no patterns: create .identity-patterns to search contents)"; exit 0; }

found=0
for p in "${patterns[@]}"; do
  echo; echo "== '$p'"
  # awk instead of grep -iF: Git Bash's grep aborts on -iF.
  hits=$(git log --all --format='%h %an <%ae> | %cn <%ce>' \
          | awk -v p="$p" 'index(tolower($0), tolower(p))')
  msg=$(git log --all -i --grep="$p" -F --format='%h message: %s')
  files=$(git grep -I -i -l -F -- "$p" $(git rev-list --all) 2>/dev/null | cut -d: -f2- | sort -u)
  [ -n "$hits$msg$files" ] && found=1
  [ -n "$hits" ]  && echo "in commit metadata:" && echo "$hits"
  [ -n "$msg" ]   && echo "in commit messages:" && echo "$msg"
  [ -n "$files" ] && echo "in file contents (any revision):" && echo "$files"
  [ -z "$hits$msg$files" ] && echo "clean"
done

exit $found
