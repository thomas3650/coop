# Hub Review Alignment Design (Issue #20)

**Date:** 2026-12-02
**Issue:** [#20 — Hub review 2026-12-02](https://github.com/thomas3650/coop/issues/20)
**Hub reference:** `thomas3650/repo-standards` @ `ab4e6d414aa7`

## Intent & Why

Align `coop` with the owner's `repo-standards` hub practices agreed in #20 while preserving `coop`'s Antigravity-only setup, its custom HACS zip release pipeline, and its strict account-safety and doc rules (`R-ACCOUNT-1`–`3`, `R-REPO-4`). Guiding principle from the owner: **everything that can be verified in CI is checked in CI**, with a clear separation between agent hooks, git pre-commit hooks, and repo CI gates.

## Goals, Non-Goals, Anti-Goals

- **Goals:**
  - Enforce all agreed `repo-standards` practices across Security, CI & gates, Architecture, Docs, Way of working, and Agents & skills.
  - Separate enforcement cleanly into three layers: agent pre-tool hook, local+CI pre-commit hooks, and unified `scripts/check` + CI workflows.
  - Record deliberate differences (`D5` Antigravity-only + read/branch-protection scope, `D6` custom HACS release pipeline) in `docs/decisions.md` in the hub's `- Differs from the hub:` format so `audit.py` passes cleanly.
- **Non-Goals:**
  - Migrating to `release-please` (`P-CI-11`, `P-CI-12`) — explicitly deferred (`D6`).
  - Maintaining parallel Claude Code files (`CLAUDE.md`, `.claude/`).
  - Running owner-only GitHub repo settings (`P-SET-1`–`5`, labels) from the agent.
- **Anti-Goals:**
  - Breaking `auto-release.yml` / `tests/test_workflows.py` invariants or `R-REPO-4` (`tests/test_docs_name_no_code.py`).
  - Blocking agent reads of `.captures/`, `captures/`, `local/`, or `decompiled/` (agents need to read scrubbed captures and decompiled sources; `.gitignore` + `tests/test_repo_hygiene.py` keep them out of git).

## Constraints

- **Workflow coupling:** Every workflow triggered on `push` to `main` must match `REQUIRED_WORKFLOWS` in `scripts/release_check.py` and `workflow_run.workflows` in `.github/workflows/auto-release.yml`, with one job named identically to the workflow (`tests/test_workflows.py`).
- **No code names in docs (`R-REPO-4`):** Every new doc under `docs/` (`security.md`, `architecture.md`, `README.md`, `way-of-working.md`, `notes.md`, `skills/*.md`) must pass `tests/test_docs_name_no_code.py`.
- **Offline test suite:** All new unit tests (agent guard, workflow invariants, `docs/README.md` completeness) run offline with zero network calls.
- **SHA-pinned actions & pre-commit revs:** Every GitHub Action `uses:` and every `.pre-commit-config.yaml` `rev:` is pinned by full commit SHA with a version comment.

## Approaches Considered

1. **3 cohesive PRs (Selected):**
   - **PR 1 — Security + CI & gates:** Lands all three enforcement layers (`guard.py` + tests, `.pre-commit-config.yaml` + `pre-commit.yml`, `scripts/check` + `scripts/check_links.py` + `check.yml` + `weekly-security.yml` + `pip-audit.yml` + `dependabot.yml` + `SECURITY.md` + `docs/security.md`). Keeps `auto-release.yml`, `REQUIRED_WORKFLOWS`, and pre-commit hooks in sync in one atomic PR, and puts CI link/doc checking in place before PR 2 and PR 3 land.
   - **PR 2 — Docs & way of working:** Lands `docs/architecture.md`, `docs/README.md`, `docs/notes.md` (replacing `docs/memory.md`), numbered `docs/decisions.md` (`D1`–`D6`), `docs/way-of-working.md`, slimmed `AGENTS.md` with `@` includes + hard rule 9, and a CI test verifying `docs/README.md` lists every top-level doc.
   - **PR 3 — Agents & skills:** Splits `.agents/agents/` into `implementer.md`, `task-reviewer.md`, `full-reviewer.md` and moves Coop-specific rules into `docs/skills/{talking-to-home-assistant,examining-endpoints}.md`, removing the two copied skills under `.agents/skills/`.
2. **6 separate PRs (Rejected):** Strictly one PR per area from #20; adds unnecessary churn on `auto-release.yml` and cross-doc links across intermediate states.

## Decisions Made (Three Enforcement Layers)

### Layer 1 — Agent hook (`.agents/hooks.json` + `.agents/hooks/guard.py`)
- **Denies on `read_file` / `view_file`:** `.env`, `.env.*` (except `.env.example`), `config/.dev-credentials`, and `config/.storage/**`.
- **Allows on `read_file` / `view_file`:** `.env.example`, `.captures/`, `captures/`, `local/`, `decompiled/`, `config/configuration.yaml`, `config/home-assistant.log`, and normal repo files.
- **Denies on `run_command`:** hook bypasses (`git commit`/`git push` with `--no-verify` or `-n`, `SKIP=...`, `git -c core.hooksPath=...`). Does **not** block `git push` to `main` (delegated to GitHub branch protection `P-SET-4`).
- **Gitignore enforcement:** Add `local/` and `captures/` to `.gitignore` and `tests/test_repo_hygiene.py`.
- **CI verification:** `tests/test_agent_guard.py` tests every allow/deny rule and `.agents/hooks.json`.

### Layer 2 — Git hooks (`.pre-commit-config.yaml` + `.github/workflows/pre-commit.yml`)
- Runs on `git commit` locally and in CI on every PR and push to `main`.
- Hooks (SHA-pinned): `gitleaks` (matching `gitleaks.yml` version), `detect-private-key`, `ruff-check --select S` (allowing `S101` in tests), `actionlint` (with `shellcheck-py`), `zizmor --offline`, `check-yaml`, `check-json`, `check-toml`, `end-of-file-fixer`, `trailing-whitespace`, `check-added-large-files` (excluding `uv.lock`), and `no-commit-to-branch --branch main`.

### Layer 3 — Repo CI gates (`scripts/check` + `.github/workflows/`)
- `scripts/check` runs `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `uv run pytest`, and `uv run python scripts/check_links.py`.
- `check.yml` replaces `lint.yml` and `tests.yml`.
- `REQUIRED_WORKFLOWS` and `auto-release.yml` update to `("check", "pre-commit", "gitleaks", "hacs", "hassfest")`.
- Every workflow job sets `timeout-minutes`; PR workflows set PR-only `concurrency`; both enforced by `tests/test_workflows.py`.
- Add `weekly-security.yml`, `pip-audit.yml`, `.github/dependabot.yml` (removing `renovate.json`), `SECURITY.md`, and `docs/security.md`.

## Left to the Builder

- Exact pin SHAs and versions copied from `thomas3650/repo-standards` @ `ab4e6d414aa7` (or current repo pins where newer).
- Updating any existing tests that reference `lint`/`tests` workflow names or `docs/memory.md` / `scripts/check_doc_links.py`.
