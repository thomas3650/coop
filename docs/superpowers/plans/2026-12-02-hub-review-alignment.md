# Hub Review Alignment (Issue #20) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align `coop` with the agreed `repo-standards` (`ab4e6d414aa7`) practices in three clean PRs (Security + CI & gates, Docs & way of working, Agents & skills) with full CI verification.

**Architecture:** Three distinct enforcement layers land in PR 1 (agent pre-tool hook tested in pytest, SHA-pinned pre-commit hooks mirrored in CI, and unified `scripts/check` + `scripts/check_links.py` + workflow invariant tests). PR 2 then lands the hub docs and slimmed `AGENTS.md` (verified immediately by PR 1's CI link/include/R-REPO-4 gates), and PR 3 splits the subagents and switches copied shared skills to `docs/skills/` facts files.

**Tech Stack:** Python 3.14, `uv`, `pytest`, `ruff`, `mypy`, `pre-commit`, GitHub Actions, Antigravity hooks/agents/skills.

**Spec:** `docs/superpowers/specs/2026-12-02-hub-review-alignment-design.md`

## Global Constraints

- Never commit on or push to `main`; every PR uses a feature branch and squash-merges.
- Every GitHub Action `uses:` and every `.pre-commit-config.yaml` `rev:` is pinned by full commit SHA with a version comment.
- Every workflow on `push` to `main` matches `REQUIRED_WORKFLOWS` in `scripts/release_check.py` and `auto-release.yml`, with one job named identically to the workflow.
- Every doc under `docs/` and `README.md` (outside `docs/superpowers/` and `docs/research/`) must pass `tests/test_docs_name_no_code.py` (`R-REPO-4`: no package/module/source-path names).
- Offline test suite only; never read `.env`, never send live requests to Coop or Home Assistant.

## Review Focus

- `guard.py` relative/symlinked path traversal (e.g., `../coop/.env`, `config/../config/.storage/core.config_entries`) must still be denied while `.env.example`, `.captures/x.flows`, `local/note.txt`, and `decompiled/Foo.java` are allowed.
- `guard.py` shell parsing must catch `SKIP=gitleaks git commit`, `git commit -nm msg`, `git -c core.hooksPath=/dev/null commit`, and chained `&&` segments without false-positiving on `git push origin feature-branch` or `git push origin main` (branch protection handles `main`).
- `scripts/check_links.py` must validate both `[text](path#anchor)` links and `@[text](path)` / `@path` includes across `AGENTS.md`, `README.md`, `docs/`, and `.agents/skills/`, skipping `docs/superpowers/` and `docs/research/`.
- `auto-release.yml` must remain `cancel-in-progress: false` (never cancel a running release), while PR workflows use `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`.
- `docs/security.md`, `docs/architecture.md`, `docs/README.md`, `docs/way-of-working.md`, and `docs/skills/*.md` must contain zero forbidden code identifiers (`coop_client`, `coop_dk`, `packages/`, `custom_components/`, `scripts/`, or `*.py` module stems).

---

## PR 1: Security + CI & Gates (`chore/hub-alignment-security-ci`)

### Task 1: Layer 1 — Agent Guard Hook & Gitignore Hygiene

**Files:**
- Create: `.agents/hooks.json`
- Create: `.agents/hooks/guard.py`
- Create: `tests/test_agent_guard.py`
- Modify: `.gitignore`
- Modify: `tests/test_repo_hygiene.py`

**Interfaces:**
- Produces: `.agents/hooks/guard.py` exporting `evaluate(payload: dict[str, Any]) -> dict[str, str]` returning `{"decision": "allow"}` or `{"decision": "deny", "reason": str}`, and CLI `main() -> int` reading JSON from stdin.

- [x] **Step 1: Write failing tests in `tests/test_agent_guard.py` and extend `tests/test_repo_hygiene.py`**
  - Add `local/x.txt` and `captures/x.flows` to `tests/test_repo_hygiene.py`.
  - In `tests/test_agent_guard.py`, test `evaluate(...)`:
    - Denies `read_file`/`view_file` on `.env`, `.env.local`, `config/.dev-credentials`, `config/.storage/core.config_entries`, and symlinked/relative traversal to `.env`.
    - Allows `read_file` on `.env.example`, `.captures/x.flows`, `captures/x.flows`, `local/note.txt`, `decompiled/Foo.java`, `config/configuration.yaml`, `config/home-assistant.log`.
    - Denies `run_command` with `git commit --no-verify -m x`, `git commit -nm x`, `git push --no-verify`, `SKIP=gitleaks git commit -m x`, `git -c core.hooksPath=/dev/null commit -m x`, and chained `echo ok && SKIP=a git commit -m x`.
    - Allows `run_command` with `git commit -m x`, `git push origin feat`, `git push origin main`, and `uv run pytest`.
    - Verifies `.agents/hooks.json` parses as JSON and invokes `python3 ./hooks/guard.py` on `run_command|read_file|view_file`.
- [x] **Step 2: Run tests to verify failure**
  - Run: `uv run pytest tests/test_agent_guard.py tests/test_repo_hygiene.py -v`
  - Expected: FAIL (`guard.py` missing, `local/` and `captures/` not gitignored).
- [x] **Step 3: Implement `.agents/hooks.json`, `.agents/hooks/guard.py`, and update `.gitignore`**
  - Add `local/` and `captures/` to `.gitignore`.
  - Implement `.agents/hooks/guard.py` adapted from `repo-standards` (`ab4e6d414aa7`): remove `check_git_push`'s `main` branch denial (keep `--no-verify` denial) and replace `FORBIDDEN_DIRS` with `.env*` (except `.env.example`), `config/.dev-credentials`, and `config/.storage/`.
  - Add `.agents/hooks.json`.
- [x] **Step 4: Run tests to verify pass**
  - Run: `uv run pytest tests/test_agent_guard.py tests/test_repo_hygiene.py -v`
  - Expected: PASS.
- [x] **Step 5: Commit**
  - `git commit -m "chore: add Antigravity pre-tool guard hook and gitignore coverage"`

### Task 2: Layer 2 — Pre-Commit Config & CI Workflow

**Files:**
- Create: `.pre-commit-config.yaml`
- Create: `.github/workflows/pre-commit.yml`
- Modify: `.github/workflows/gitleaks.yml`

**Interfaces:**
- Produces: workflow `pre-commit` with single job `pre-commit` running on `push` (`main`) and `pull_request`, with `timeout-minutes` and PR-only `concurrency`.
- Pins `gitleaks` at `v8.30.1` in both `.pre-commit-config.yaml` and `gitleaks.yml` (`GITLEAKS_VERSION: 8.30.1`).

- [x] **Step 1: Add `.pre-commit-config.yaml` from `repo-standards` (`ab4e6d414aa7`)**
  - Include `pre-commit-hooks` (`no-commit-to-branch --branch main`, `check-yaml`, `check-json`, `check-toml`, `end-of-file-fixer`, `trailing-whitespace`, `detect-private-key`, `check-added-large-files --enforce-all` excluding `^uv\.lock$`), `gitleaks` (`v8.30.1`), `actionlint` (with `shellcheck-py==0.11.0.1`), `zizmor` (`--no-progress --offline`), and `ruff-check --select S` (allowing `S101` in tests). Omit `no-push-to-main` (delegated to branch protection).
- [x] **Step 2: Add `.github/workflows/pre-commit.yml` and align `gitleaks.yml` version**
  - `pre-commit.yml`: `name: pre-commit`, `permissions: { contents: read }`, PR-only `concurrency`, single job `pre-commit` with `timeout-minutes: 10`, SHA-pinned actions, `persist-credentials: false`, running `pre-commit run --all-files`.
  - Update `gitleaks.yml` to pin `GITLEAKS_VERSION: 8.30.1`, add `timeout-minutes: 10`, and PR-only `concurrency`.
- [x] **Step 3: Verify YAML and hooks**
  - Run: `uv run actionlint && uv run zizmor --offline .github/workflows`
  - Expected: 0 errors.
- [x] **Step 4: Commit**
  - `git commit -m "ci: add pre-commit hooks and pre-commit workflow"`

### Task 3: Layer 3 — `scripts/check`, `scripts/check_links.py`, `check.yml`, Workflow Tests, Weekly Security, Dependabot & Security Docs

**Files:**
- Create: `scripts/check` (executable)
- Create: `scripts/check_links.py` (replaces `scripts/check_doc_links.py`)
- Delete: `scripts/check_doc_links.py`
- Create: `.github/workflows/check.yml`
- Delete: `.github/workflows/lint.yml`, `.github/workflows/tests.yml`
- Create: `.github/workflows/weekly-security.yml`
- Create: `.github/workflows/pip-audit.yml`
- Create: `.github/dependabot.yml`
- Delete: `renovate.json`
- Create: `SECURITY.md`, `docs/security.md`
- Create: `tests/test_check_links.py`
- Modify: `scripts/release_check.py`, `.github/workflows/auto-release.yml`, `.github/workflows/release.yml`, `.github/workflows/hacs.yml`, `.github/workflows/hassfest.yml`, `.github/workflows/version-check.yml`, `tests/test_workflows.py`, `README.md`, `AGENTS.md`, `.agents/skills/writing-coop-docs/SKILL.md`, `.agents/agents/coop-implementer.md`

**Interfaces:**
- Produces: `scripts/check` (exit 0 iff `ruff check`, `ruff format --check`, `mypy`, `pytest`, `scripts/check_links.py` all pass); `REQUIRED_WORKFLOWS = ("check", "pre-commit", "gitleaks", "hacs", "hassfest")`.

- [x] **Step 1: Write failing tests in `tests/test_workflows.py` and `tests/test_check_links.py`**
  - In `tests/test_workflows.py`, add assertions:
    - Every job in every workflow has `timeout-minutes` (`P-CI-4`).
    - Every workflow with `pull_request` trigger has a `concurrency` block with `cancel-in-progress` set to cancel PR runs only (`P-CI-5`).
    - `gitleaks.yml` sets `GITLEAKS_VERSION` matching the `gitleaks` `# frozen: v...` version in `.pre-commit-config.yaml` (`P-SEC-1`).
  - In `tests/test_check_links.py`, test `check_links.py` catches broken `[text](target#anchor)` and broken `@[text](target)` / `@path` includes, and passes on valid ones.
- [x] **Step 2: Run tests to verify failure**
  - Run: `uv run pytest tests/test_workflows.py tests/test_check_links.py -v`
  - Expected: FAIL.
- [x] **Step 3: Implement `scripts/check`, `scripts/check_links.py`, workflows, Dependabot, `SECURITY.md`, and `docs/security.md`**
  - Write `scripts/check_links.py` (supporting Markdown links, anchors, and `@[...](...)` / `@path` includes across `AGENTS.md`, `README.md`, `docs/`, `.agents/skills/`, skipping `docs/superpowers/`, `docs/research/`, `docs/archive/`).
  - Write executable `scripts/check`.
  - Replace `lint.yml` + `tests.yml` with `check.yml` (`name: check`, job `check`, `timeout-minutes: 15`, PR-only `concurrency`).
  - Update `REQUIRED_WORKFLOWS` in `scripts/release_check.py` and `auto-release.yml` to `("check", "pre-commit", "gitleaks", "hacs", "hassfest")`.
  - Add `timeout-minutes` to every job in `auto-release.yml`, `release.yml`, `hacs.yml`, `hassfest.yml`, `version-check.yml`, and PR-only `concurrency` to `hacs.yml`, `hassfest.yml`, `version-check.yml`.
  - Add `weekly-security.yml` and `pip-audit.yml` (SHA-pinned, `timeout-minutes`, `permissions: { contents: read }`).
  - Replace `renovate.json` with `.github/dependabot.yml` (`github-actions`, `pre-commit`, `uv`, monthly, `cooldown: { default-days: 7 }`).
  - Add `SECURITY.md` and `docs/security.md` (obeying `R-REPO-4`, zero code names).
  - Update `check_doc_links.py` references in `README.md`, `AGENTS.md`, `.agents/skills/writing-coop-docs/SKILL.md`, and `.agents/agents/coop-implementer.md`.
- [x] **Step 4: Run full gate suite**
  - Run: `./scripts/check && uv run actionlint && uv run zizmor --offline .github/workflows`
  - Expected: PASS (all tests, ruff, mypy, check_links, actionlint, zizmor green).
- [x] **Step 5: Commit, push, open PR 1, wait for CI, squash-merge**

---

## PR 2: Docs & Way of Working (`docs/hub-alignment-docs`)

### Task 4: Architecture, Doc Map, Notes, Numbered Decisions, Way of Working & Slimmed `AGENTS.md`

**Files:**
- Create: `docs/architecture.md`
- Create: `docs/README.md`
- Create: `docs/way-of-working.md`
- Move: `docs/memory.md` → `docs/notes.md`
- Create: `tests/test_docs_map.py`
- Modify: `docs/decisions.md`, `AGENTS.md`, `.agents/skills/writing-coop-docs/SKILL.md`, `README.md`

**Interfaces:**
- Produces: `AGENTS.md` with `@[Way of working](docs/way-of-working.md)`, `@[Documentation map](docs/README.md)`, `@[Security](docs/security.md)`, `@[Notes](docs/notes.md)` and hard rule 9 (`P-SEC-4`); numbered `docs/decisions.md` (`D1`–`D6`) with `- Differs from the hub:` lines.

- [x] **Step 1: Write failing test `tests/test_docs_map.py`**
  - Assert every top-level `.md` file in `docs/` (excluding `README.md`) is linked in `docs/README.md`.
- [x] **Step 2: Run test to verify failure**
  - Run: `uv run pytest tests/test_docs_map.py -v`
  - Expected: FAIL (`docs/README.md` missing).
- [x] **Step 3: Write the docs and update `AGENTS.md` (using `writing-coop-docs`, obeying `R-REPO-4`)**
  - Create `docs/architecture.md` (Parts, Contracts, Where data lives — no code names).
  - Create `docs/README.md` mapping every doc in `docs/`.
  - Rename `docs/memory.md` → `docs/notes.md` and add a *Dates to renew* table.
  - Convert `docs/decisions.md` to numbered `D1`–`D6` entries, including `D5` (Antigravity-only + `.captures/`/`local/` read allowance + branch protection for `main` push) and `D6` (custom HACS release pipeline) with exact `- Differs from the hub: P-…-n (as of hub practice dated YYYY-MM-DD)` lines.
  - Create `docs/way-of-working.md` (issue → spec → plan → draft PR → review → squash merge, git worktrees per session, `status: active`/`status: in PR` labels, Coop's per-phase workflow & domain-language rules).
  - Slim `AGENTS.md` to an index with hard rules (including hard rule 9 for untrusted input) and `@[...](...)` includes.
  - Update any `docs/memory.md` references in `writing-coop-docs/SKILL.md` and `README.md`.
- [x] **Step 4: Run full gate suite**
  - Run: `git add -A && ./scripts/check`
  - Expected: PASS (`test_docs_map.py`, `test_docs_name_no_code.py`, `check_links.py` all green).
- [x] **Step 5: Commit, push, open PR 2, wait for CI, squash-merge**

---

## PR 3: Agents & Skills (`chore/hub-alignment-agents-skills`)

### Task 5: Split Subagents & Switch Shared Skills to `docs/skills/` Facts Files

**Files:**
- Create: `.agents/agents/implementer.md`
- Create: `.agents/agents/task-reviewer.md`
- Create: `.agents/agents/full-reviewer.md`
- Delete: `.agents/agents/coop-implementer.md`, `.agents/agents/coop-reviewer.md`
- Create: `docs/skills/talking-to-home-assistant.md`
- Create: `docs/skills/examining-endpoints.md`
- Delete: `.agents/skills/talking-to-home-assistant/SKILL.md`, `.agents/skills/examining-coop-endpoints/SKILL.md`
- Modify: `AGENTS.md`, `docs/README.md`, `docs/way-of-working.md`

- [x] **Step 1: Create `implementer.md`, `task-reviewer.md`, `full-reviewer.md` under `.agents/agents/`**
  - All pinned to `model: gemini-4-neon-medium`, `subagent: true`, `mainAgent: false`, reviewers read-only (`tools: [read_file, run_command]`), preserving Coop's account-lock invariants and mutation-testing checks.
  - Remove `coop-implementer.md` and `coop-reviewer.md`.
- [x] **Step 2: Create `docs/skills/talking-to-home-assistant.md` and `docs/skills/examining-endpoints.md`**
  - Migrate every Coop-specific rule (never delete items / never clear Indkøbte varer, one Coop session at a time, dev HA at `localhost:8123`, Coop API capture/static-read rules) into the hub's facts-file format, obeying `R-REPO-4`.
  - Delete `.agents/skills/talking-to-home-assistant/` and `.agents/skills/examining-coop-endpoints/` (keep `.agents/skills/writing-coop-docs/`).
  - Update `AGENTS.md`, `docs/README.md`, and `docs/way-of-working.md` references.
- [x] **Step 3: Run full gate suite**
  - Run: `git add -A && ./scripts/check`
  - Expected: PASS (zero broken links, zero code names in `docs/`, all tests green).
- [x] **Step 4: Commit, push, open PR 3 (`Closes #20`), wait for CI, squash-merge**
