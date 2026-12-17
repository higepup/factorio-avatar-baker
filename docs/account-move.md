# Moving the repo to another account

This repo may move to a different GitHub account (e.g. at release). The history must not
reveal the current owner's account, so:

## Rules now

- Commit identity is always `factorio-avatar-baker <dev@factorio-avatar-baker.invalid>`: set repo-locally
  (`git config user.name/user.email`, never `--global`) on the owner's machine, and by
  `scripts/cloud-setup.sh` in cloud sessions. If `git log` shows another identity on a new
  commit, fix the config before pushing more.
- Never write the owner's username, email, real name or local paths (home directories,
  drive letters) into files, commit messages, branch names or PR titles. Refer to
  "this repo", and to other repos by public URL.
- Merge PRs by a **local squash** only, never with GitHub's merge button or `gh pr merge`:
  GitHub authors those commits as the merging account (and merge commits contain
  `from <user>/<branch>`). Steps in [workflow.md](workflow.md#merging-locally-never-on-github).
- `bash scripts/check-identity.sh` exits non-zero if any commit on any ref isn't the neutral
  identity or any `.identity-patterns` string is found; run it before every push to `main`.
- Commits made before these rules (under a personal identity) stay as they are until the
  move; don't force-push to fix them now.
- Issues and PRs are copied to the new repo with their numbers kept, but their
  original authors and dates are lost. Keep anything worth keeping in `design/` or
  `docs/`, not only in issue threads.

## At move time

Use the `repo-account-move` skill; it has the scripts. In short:

1. Put the strings to hide in `.identity-patterns` (gitignored), one per line.
2. `bash scripts/check-identity.sh` lists every author/committer and every hit.
3. Rewrite on a **fresh clone** (`pip install git-filter-repo`):
   - `git filter-repo --mailmap <file>` mapping every old identity to the new one
     (match the old identity's style: a real email for a real one, the new account's
     `ID+name@users.noreply.github.com` or the neutral identity otherwise)
   - `--replace-message` / `--replace-text` for any hits in messages or files
4. Re-run the check until it's clean (exit code 0).
5. Create a **new** repo on the new account and push. Don't use GitHub's Transfer:
   it leaves a redirect from the old name and keeps issue/PR authors.
6. Recreate labels, copy issues and open PRs (numbers kept), set squash-only merges
   again, then delete or archive the old repo.
   Reconnect the cloud agent service to the new account (cloud PRs are opened as whichever GitHub
   account is connected).

Not covered by this: GitHub and the AI service provider can still link accounts
(IP, devices, billing).
