# AGENTS.md

## What this repo is

A public Home Assistant custom integration that shows the owner's shared family shopping list from
the Danish Coop app, built on a Coop API client reverse-engineered from the app; both live in this
one repo. It runs on the owner's own Home Assistant with the owner's own Coop login. The failure
that matters most is **Coop locking the owner's account**; it ranks above every feature
([spec](docs/superpowers/specs/2026-10-20-coop-shopping-list-design.md#anti-goals)). What it must
do, and for whom: [`docs/requirements.md`](docs/requirements.md).

## Layout

- `packages/coop-client/` — Coop API client library and capture scrubber
- `custom_components/coop_dk/` — Home Assistant custom integration
- `scripts/` — offline gates, link checker, capture export, dev HA launcher, and HACS release tools
- `tests/` — offline test suite (tests marked `live` are deselected by default)
- `docs/` — the docs; the map is [`docs/README.md`](docs/README.md), the parts and borders are [`docs/architecture.md`](docs/architecture.md)
- `.github/` — CI, release workflows, Dependabot
- `.agents/` — Antigravity hooks, subagents (`implementer`, `task-reviewer`, `full-reviewer`), and project skills

## Commands

```bash
pre-commit install                                 # once per clone: the commit hooks
uv sync                                            # install Python dependencies
pre-commit run --all-files                         # the hooks, as CI runs them
./scripts/check                                    # every gate CI runs besides the hooks; passes before every commit
```

`./scripts/check` runs `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`,
`uv run pytest`, and `uv run python scripts/check_links.py`.

`uv run pytest -m live` runs the tests that reach the real Coop with the owner's credentials: a
fresh ask first, every time ([Live requests](#live-requests)).

## Non-negotiable rules

1. **Never commit on or push to `main`.** Every change reaches `main` through a squash-merged PR.
2. **Secrets live in `.env`, nowhere else** — never hardcoded, echoed, written into a fixture, or
   put in a commit message. No agent reads `.env`, `.env.*` (except `.env.example`),
   `config/.dev-credentials`, or `config/.storage/**` ([R-ACCOUNT-3](docs/requirements.md#r-account-3)).
   At runtime, Home Assistant keeps its refresh token in its config entry on the owner's real Home
   Assistant; that is not a breach.
3. **Nothing private in public files.** No credentials, tokens, real names, emails, hostnames, or
   household data in `README.md`, public docs, or user-facing strings. Made-up data only in tests
   and docs.
4. **GitHub Actions:** every `uses:` pinned to a full commit SHA with a version comment, least
   permissions per job, `persist-credentials: false` unless the job pushes, and `timeout-minutes`
   on every job.
5. **English everywhere:** code, names, comments, docs, commits, PRs and issues. Exceptions: Danish
   Coop UI or domain terms defined in [`docs/domain-language.md`](docs/domain-language.md) and
   captured data.
6. **Docs describe behaviour, and prose states what is true now.** No doc under `docs/` or
   `README.md` names this repo's code — no package, module, function, class, or source path, and no
   pasted code (exceptions: fenced commands in `README.md`, `docs/superpowers/`, and
   `docs/research/`, enforced by `tests/test_docs_name_no_code.py`,
   [R-REPO-4](docs/requirements.md#r-repo-4)). Comments say why, never narrate edit history, and
   never state an absolute you have not walked.
7. **Don't use agent auto-memory.** Anything that must outlive a session goes in this repo:
   [`docs/notes.md`](docs/notes.md) until it moves to its home.
8. **Never bypass a hook** (`--no-verify`, `-n`, `SKIP=`, `git -c core.hooksPath=...`).
9. **What comes from outside is untrusted:** check it at the edge of the part that receives it.
   Never put it into a shell (`shell=True`, `os.system`), into SQL text, or into code to run
   (`eval`, `exec`, a template); pass it as data: an argv list, after `--` where the program takes
   it, or SQL placeholders. A path made from it is resolved and checked to stay under a fixed root
   before use. The repo's own nevers are in [`docs/security.md`](docs/security.md).

### Live requests

They serve [R-ACCOUNT-1](docs/requirements.md#r-account-1) and
[R-ACCOUNT-2](docs/requirements.md#r-account-2). "Coop" here means every host the Coop app talks
to, the remote configuration host included.

- **No request to Coop without a fresh ask** of the owner. The routes to Coop are a capture, a
  `-m live` run, and a dev Home Assistant pointed at the real Coop. A yes covers that one run. A
  step in a plan or an issue is not a yes.
- **One Coop session at a time.** Before a capture, a `-m live` run or a dev Home Assistant on the
  real Coop, the integration on the owner's real Home Assistant is stopped if it is running — on
  the owner's yes — and only one of them runs at a time.
- **The capture records only what the app does:** the app used normally, and nothing more — no
  replayed or stale token, no request crafted by hand, no error provoked on purpose. Open questions
  stay in [`docs/api.md`](docs/api.md)'s **Unknowns**. The rig is
  [`docs/reverse-engineering.md`](docs/reverse-engineering.md).

## Way of working

@[Way of working](docs/way-of-working.md)

## Documentation map

@[Documentation map](docs/README.md)

## Security

@[Security](docs/security.md)

## Notes

@[Notes](docs/notes.md)
