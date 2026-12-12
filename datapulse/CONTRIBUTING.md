# Contributing & Branching Strategy

Two people, three days: keep it simple so `main` is always demo-able.

## Branches
| Branch | Purpose | Rules |
|---|---|---|
| `main` | Always runs, always demo-ready. Judges see this. | Protected. Changes only via Pull Request. |
| `feature/<area>-<short-name>` | One task, one branch | Branch from `main`, merge back within hours, then delete |
| `fix/<short-name>` | Bug fixes | Same as above |
| `docs/<short-name>` | README / docs only | Same as above |

Examples: `feature/engine-schema-diff`, `feature/ui-health-gauge`, `feature/impact-ast-scanner`, `docs/readme-demo`.

## Daily workflow
```bash
git checkout main && git pull
git checkout -b feature/engine-schema-diff
# ...work, commit small and often...
git push -u origin feature/engine-schema-diff
# open a Pull Request on GitHub -> the OTHER member reviews -> merge
```

## Pull Request rules
1. Every change to `main` goes through a PR. Never push directly.
2. The other teammate reviews and approves (this is visible evidence of collaboration for the Open-Source Quality criterion).
3. Use **"Create a merge commit"** (not squash) so each person's individual commits stay visible in history.
4. Keep PRs small (under ~300 lines) so reviews are fast.
5. `pytest` must pass before merging.

## Commit messages (Conventional Commits)
`feat: add schema diff for added/removed columns`
`fix: handle empty CSV in loader`
`docs: add architecture diagram`
`test: cover PSI on categorical columns`
`chore: update requirements`

## Identity
Each member commits from their **own** GitHub account (`git config user.name` / `user.email`). Do not commit as each other. The rulebook requires accurate representation of each member's contribution.

## Secrets
- Real keys live only in `.env` (git-ignored). Only `.env.example` is committed.
- Before every push to `main`: `git grep -nE "AIza|AKIA|api[_-]?key\s*=" -- . ':!.env.example'`
- If a key is ever committed: revoke it immediately. Deleting the commit is not enough.

## Branch protection (set on GitHub once the repo exists)
Settings -> Branches -> Add rule for `main`: require a pull request before merging, require 1 approval.
