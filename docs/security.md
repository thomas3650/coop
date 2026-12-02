# Security

What this repository must protect, where it meets the outside, and what keeps it safe: a short
threat model, kept true. A change that adds a secret, an input from outside, an outbound call, a
security never, or a check updates this document in the same PR.

This file is public: no hostnames, IPs, account IDs, or paths from the owner's machines.

## Secrets

| Secret | Where it lives | Used by | What an attacker would get |
| --- | --- | --- | --- |
| Owner's Coop credentials | `.env` locally (gitignored) | Live tests and local dev setup, only with a fresh ask | Access to the owner's Coop account and shared household shopping list |
| Coop refresh token | Home Assistant config entry on the owner's Home Assistant | The Home Assistant integration at runtime | Ongoing access to the owner's Coop session and shared shopping list |
| Raw app traffic captures | Local capture folders (gitignored) | Local flow export and scrubber before any finding is committed | Tokens, member identifiers, and household shopping list contents |

## Where it meets the outside

| Direction | What | From or to | Checked or limited where |
| --- | --- | --- | --- |
| In | Recorded traffic captures | Local proxy export | Scrubbed and read by hand before anything is committed ([redaction](api-standard.md#redaction)) |
| In | Release metadata and PR titles | GitHub Actions pull-request and push events | Passed through environment variables and validated by the release check |
| Out | Coop API requests | Coop hosts observed in app captures | Deselected in offline test runs; live runs and captures require a fresh ask ([`AGENTS.md`](../AGENTS.md#live-requests)) |

## What it never does

The rules in [`AGENTS.md`](../AGENTS.md#non-negotiable-rules) and:

- Never reads `.env`, dev credentials, or Home Assistant storage files from an agent session.
- Never sends a request to Coop during an offline test run or without a fresh ask from the owner.
- Never commits raw captures, tokens, member identifiers, or household list items.
- Never adds a path to delete items or clear Indkøbte varer from the shared list ([`decisions.md`](decisions.md)).

## What keeps it so

| Check | Runs | Catches |
| --- | --- | --- |
| Agent pre-tool guard | Before agent file reads and shell commands | Agent reads of secret files and git hook bypass flags |
| gitleaks | Pre-commit locally, CI on PRs and pushes to `main`, and the whole history every Monday | Secrets in staged changes, PRs, commits, and older history under newer rules |
| ruff security rules (S) | Pre-commit and CI | Shell injection, weak crypto, and hardcoded credentials in Python |
| zizmor and actionlint | Pre-commit, CI, and zizmor online every Monday | Unsafe GitHub Actions triggers, overly wide permissions, unpinned or vulnerable actions |
| SHA pins | Workflow files and pre-commit hook configuration | An action or hook moved under a mutable tag |
| Dependabot version updates | GitHub, monthly with a 7-day cooldown | Stale GitHub Actions, pre-commit hook revs, and locked Python dependencies |
| pip-audit | Every Monday via scheduled workflow | Known vulnerabilities in locked Python dependencies |
| Repo hygiene and doc checks | Offline test suite and CI | Untracked secret paths missing from `.gitignore`, code names leaking into docs, broken doc links |

Release and CI workflow rules live in [`releasing.md`](releasing.md). GitHub notifies the owner of
a failed scheduled run when Actions notifications are enabled, and disables scheduled workflows in
public repositories after 60 days of inactivity.

## When something is found

1. **A leaked secret:** revoke or rotate it first at its source. Removing it from git is not
   enough because history and clones keep it. Then fix how it leaked.
2. **A vulnerability:** report or track it through a private GitHub security advisory
   ([`SECURITY.md`](../SECURITY.md)), never a public issue.
3. Record lasting lessons in [`memory.md`](memory.md).
