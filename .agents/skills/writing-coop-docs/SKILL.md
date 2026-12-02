---
name: writing-coop-docs
description: Use when writing or updating any documentation in this repo — a decision entry, a dated research finding, a requirement, a domain term, a notes entry — and when deciding which doc a new fact belongs in.
---

# Writing coop docs

The job is to keep a fact findable, not to add prose. **The default size of a
change here is one table row or one short entry.**

## Where a fact goes

The full map is [`docs/README.md`](../../../docs/README.md).

| Doc | Holds | Shape |
|---|---|---|
| `docs/decisions.md` | lasting decisions (`D1`, `D2` …) and deliberate differences from the hub | one numbered entry (`### D<n>: <title>`) with Date, Status, Decision, Why, Source |
| `docs/superpowers/specs/` | the current design and its deferred work, one spec per phase or change | while a phase is underway, the only edit is its "Not in this phase" list |
| `docs/superpowers/plans/` | the task list a phase was built from | tick checkboxes as tasks land; leave it alone once the phase is merged |
| `docs/requirements.md` | what the owner wants, as user stories | one story, with an `R-<AREA>-<n>` anchor |
| `docs/domain-language.md` | the project's vocabulary | one term + its definition + what it is not |
| `docs/architecture.md` | the parts, their contracts, and where data lives | update only when the cut or a contract changes |
| `docs/security.md` | the threat model, security nevers, and checks | update in the same PR when a secret, boundary, never, or check changes |
| `docs/way-of-working.md` | the change flow, conventions, doc rules, and review process | update only when the process changes |
| `docs/notes.md` | the inbox: new learnings, what the owner said, and dates to renew | one dated bullet (mark owner direction with **(owner)**); move out when it settles |
| `docs/research/` | a dated snapshot of something a live request or an experiment showed | a new dated file, plus its row in `docs/research/README.md`; not kept up to date |
| `docs/api.md` | the Coop API as observed: hosts, the bootstrap, one entry per endpoint, and **Unknowns** | one entry in the shape `docs/api-standard.md` sets, every claim **measured** or **inferred**; never a decompiled class name |
| `docs/api-standard.md` | the shape of a `docs/api.md` entry, redaction and the checklist | change only when the standard itself changes |
| `docs/reverse-engineering.md` | how this project's capture rig differs from nortecgo's and nota's | one delta row; what a run showed goes in `docs/research/` |
| `docs/releasing.md` | how a merge releases, and what differs from HA-NortecGo's release rules | one row in its table |
| `AGENTS.md` | layout, commands, and non-negotiable rules | a rule, only when it binds behaviour |

Precedence when documents disagree: **code > `docs/research/` >
`docs/requirements.md`.**

## Rules

- **Never create a new top-level doc without adding a row to `docs/README.md`.**
  Ask first; the answer is nearly always a row in an existing doc.
- **Never restate what another doc says.** Link it. A duplicated fact becomes a
  contradiction the first time one copy is corrected.
- Tables and one-line sentences over paragraphs. Cut every sentence that does not
  change what a reader does.
- **State what is true now.** Never narrate the document's own edit history.
  Correct the claim and stop; `git log` holds the rest. A date earns its place
  only when it justifies a constraint that binds today.
- **Never write an absolute you have not walked.** Walk the call graph to the
  leaf, or read the payload in `docs/research/`. If you have not, write the
  narrower thing you established.
- **Docs describe behaviour.** Outside `docs/superpowers/` and `docs/research/`,
  no doc names this repo's packages, modules, functions or classes, a source
  path, or pasted code; a README command is allowed in a fenced block
  (`AGENTS.md`, Non-negotiable rules). `tests/test_docs_name_no_code.py`
  enforces it.
- Use the terms in `docs/domain-language.md`.
- Never write a credential, a token, a real name or an email into a doc.
- After editing, run
  `uv run python scripts/check_links.py` (or `python3` without uv) and
  `uv run pytest tests/test_docs_name_no_code.py tests/test_docs_map.py`.
