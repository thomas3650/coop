# Security

What this repository must protect, where it meets the outside, and what keeps it safe: a short
threat model, kept true. A change that adds a secret, an input from outside, an outbound call, a
security never, or a check updates this document in the same PR.

This file is public: no hostnames, IPs, account IDs, or paths from the owner's machines.

## Secrets

| Secret | Where it lives | Used by | What an attacker would get |
| --- | --- | --- | --- |
| Owner's Coop credentials | `.env` locally (gitignored) | Live tests and local dev setup, only with a fresh ask | Access to the owner's Coop account and shared household shopping list |
| Coop access and refresh tokens | Home Assistant config entry on the owner's Home Assistant, in plain text ([below](#the-coop-tokens-in-the-config-entry)) | The Home Assistant integration at runtime | Ongoing access to the owner's Coop session: the shared shopping list and the owner's receipts |
| The [login session](domain-language.md#dl-login-session) and the login's id token | The same config entry, in plain text, after an [email login](domain-language.md#dl-email-login) | Kept only; nothing sends them yet | A new Coop session without MitID, for as long as Coop keeps the login session (two years, as Coop sets it) |
| The email or phone the owner logs in with | The same config entry, after a login | Filled in at the next re-login and sent to Coop's login page | Personal data; with the owner's MitID, the start of a login |
| [MCP token](domain-language.md#dl-mcp-token) | Shown once to the owner, then only in the agents' own configuration; Home Assistant keeps only its SHA-256 fingerprint, in the config entry's options | Agents, on every request to the MCP server | The six Coop tools: read and change the shared list, read the owner's receipts, back to a date at most 250 receipts at a time. Nothing else in the house, and no delete |
| Raw app traffic captures | Local capture folders (gitignored) | Local flow export and scrubber before any finding is committed | Tokens, member identifiers, and household shopping list contents |

### The Coop tokens in the config entry

The Coop tokens sit in the config entry in plain text, as every Home Assistant integration keeps its
login: Home Assistant offers no encrypted store, and a key kept on the same disk would protect
nothing from whoever can read that disk (the owner's call, 2026-12-05). Their protection is the
protection of the Home Assistant host and its backups.

### The MCP token

- Made from 32 random bytes and shown once, in the integration's options; on submit only its
  SHA-256 fingerprint is kept. A new token replaces the old; removing it turns the endpoint off.
- Each request's token is hashed and compared with the fingerprint in constant time.
- A missing or wrong token answers 401 and counts as a failed login toward Home Assistant's IP ban,
  when the owner has turned that ban on.
- Never logged, in full or in part.

## Where it meets the outside

| Direction | What | From or to | Checked or limited where |
| --- | --- | --- | --- |
| In | Recorded traffic captures | Local proxy export | Scrubbed and read by hand before anything is committed ([redaction](api-standard.md#redaction)) |
| In | Release metadata and PR titles | GitHub Actions pull-request and push events | Passed through environment variables and validated by the release check |
| In | Requests to the MCP server | Agents, over Home Assistant's HTTP server (from the internet, when the owner gives Home Assistant a public address) | Off (404) without an MCP token; the token check before anything else; a body over 64 KiB answered 413; every tool's input checked against its schema (unknown fields, wrong types, over-long text refused) before anything runs; a receipt id checked for its shape (1–64 letters, digits, `-` or `_`) before it goes into a request path, and refused unless it is among the receipts the hub has read since it loaded; `since` checked as a date, `YYYY-MM-DD`, not after today |
| In | The get receipts action | Any Home Assistant user, script or automation of the house: Home Assistant does not limit an action to admins | `since` and a receipt id checked at the action's schema and again as for the MCP server; both together refused; a walk at most 10 pages, 2 seconds apart, with 2 seconds between one walk's last page and the next walk's first; lines only for one receipt |
| In | Addresses pasted into setup | The owner's browser | Capped at 8192 characters; read as data and accepted only as a continuation of this login's own request |
| In | The email or phone typed into setup | The owner | Stripped, 1 to 254 characters, sent only as a JSON value to Coop's login page; never logged |
| In | Coop's login pages' answers to the email login | Coop's login hosts | Each status, each redirect's address, the login session cookie and the email call's answer checked against what the capture showed; anything else ends the attempt, and the owner gets the paste-back login. The client sends each request once; the web library may resend a page load once on a dropped connection. An unreachable Coop or a code exchange that fails for now spends the attempt and asks for the email again. The login's cookies live in a web session of its own, closed when the attempt ends |
| In | Coop's answers | Coop hosts | Every answer read up to 1,000,000 bytes, then refused; an answer of an unexpected shape is a failure, not a guess |
| In | Coop's receipt page (HTML) | Coop's receipt host | Parsed into fields and never rendered or passed on; the member number, transaction and receipt numbers, payment and address dropped at the parse; a page whose till total disagrees or whose lines differ from the total by more than 1.00 kr is answered as unparsed (a mismatch up to 1.00 kr with matching till total carries a warning) |
| Out | Coop API requests | Coop hosts observed in app captures | Deselected in offline test runs; live runs and captures require a fresh ask ([`AGENTS.md`](../AGENTS.md#live-requests)). At runtime: the list once per [read interval](domain-language.md#dl-read-interval) and the last receipt once per [receipt interval](domain-language.md#dl-receipt-interval); otherwise only on a change to the list, the refresh button, the get receipts action, an agent's tool call, or a setup step the owner submits. One at a time, and none after a [refused refresh](domain-language.md#dl-refused-refresh), across restarts and reloads, until the owner logs in again |

## What it never does

The rules in [`AGENTS.md`](../AGENTS.md#non-negotiable-rules) and:

- Never reads `.env`, dev credentials, or Home Assistant storage files from an agent session.
- Never sends a request to Coop during an offline test run or without a fresh ask from the owner.
- Never commits raw captures, tokens, member identifiers, or household list items.
- Never adds a path to delete items or clear Indkøbte varer from the shared list ([`decisions.md`](decisions.md)).
- Never offers an MCP tool that deletes, clears or renames; the client's request path does not send a delete.
- Never stores the MCP token, and never logs it, a Coop token, a login code, a pasted address, the login session, the login's id token or the email or phone. The logs carry
  fixed reasons, an error's type and message, the host of a service that answered 401, and the fields of Coop's
  error answer to a refused refresh (`error`, `error_description`, `error_hint`, `error_debug`) as Coop sent them,
  up to 500 characters each.
- Never accepts a Home Assistant login on the MCP server: only the MCP token opens it.
- Never calls Coop in the background beyond the two scheduled reads, the list and the last receipt, each no more often than its interval allows.
- Never hands an agent, the action or the sensor a receipt's member number, transaction or receipt numbers, payment lines or the store's address.

Every user of the house's Home Assistant can read the owner's receipts: the [Last receipt](domain-language.md#dl-last-receipt) sensor shows the newest one with its lines, and the get receipts action answers anyone who may call actions. Its lines never enter Home Assistant's history.

## What keeps it so

| Check | Runs | Catches |
| --- | --- | --- |
| Agent pre-tool guard | Before agent file reads and shell commands | Agent reads of secret files and git hook bypass flags |
| gitleaks | Pre-commit locally, CI on PRs and pushes to `main`, and the whole history every Monday | Secrets in staged changes, PRs, commits, and older history under newer rules |
| ruff security rules (S) | Pre-commit and CI | Shell injection, weak crypto, and hardcoded credentials in Python |
| zizmor and actionlint | Pre-commit, CI, and zizmor online every Monday | Unsafe GitHub Actions triggers, overly wide permissions, unpinned or vulnerable actions |
| SHA pins | Workflow files and pre-commit hook configuration | An action or hook moved under a mutable tag |
| Dependabot version updates | GitHub, monthly with a 7-day cooldown | Stale GitHub Actions, pre-commit hook revs, and locked Python dependencies |
| pip-audit | Every Monday via scheduled workflow | Known vulnerabilities in the locked runtime dependencies that ship; test and dev tooling is not audited |
| Repo hygiene and doc checks | Offline test suite and CI | Untracked secret paths missing from `.gitignore`, code names leaking into docs, broken doc links |

Release and CI workflow rules live in [`releasing.md`](releasing.md). GitHub notifies the owner of
a failed scheduled run when Actions notifications are enabled, and disables scheduled workflows in
public repositories after 60 days of inactivity.

## When something is found

1. **A leaked secret:** revoke or rotate it first at its source. Removing it from git is not
   enough because history and clones keep it. Then fix how it leaked.
2. **A vulnerability:** report or track it through a private GitHub security advisory
   ([`SECURITY.md`](../SECURITY.md)), never a public issue.
3. Record lasting lessons in [`notes.md`](notes.md).
