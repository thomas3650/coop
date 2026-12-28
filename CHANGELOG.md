# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.4.3] - 2026-12-28

### Fixed

- A re-login that was closed halfway asks, when opened again, whether to continue or to start a new
  login; before, it kept the old one until it was cancelled. The texts say to close old Coop tabs
  first ([#58](https://github.com/thomas3650/coop/issues/58)).
- A finished re-login no longer logs Home Assistant's warning about the update listener
  ([#58](https://github.com/thomas3650/coop/issues/58)).

## [0.4.2] - 2026-12-27

### Changed

- The log says when the login was refreshed, and whether Coop gave a new refresh token, at info
  level.

### Fixed

- The Coop login ended about every seven days: Home Assistant refreshed it only once the access
  token had expired, and Coop's refresh token has expired by then too. It now refreshes once a day,
  with a read or a change it makes anyway. If you are asked to log in to Coop, do that once more
  after the update.
- A refused refresh no longer ends the login while the access token still works. The refused
  refresh token is never sent again. The login ends when the access token expires, or after Coop
  has answered it with 401 for three hours.

## [0.4.1] - 2026-12-17

### Removed

- The email login: Coop's edge refuses Home Assistant on the login's pages, so every email login
  fell back to the paste-back login after a refused request. Setup and re-login go straight to the
  paste-back login again, as in 0.3.3. What 0.4.0's email login kept in the config entry is removed
  at the next re-login.

## [0.4.0] - 2026-12-17

### Added

- Log in with your email or phone: Home Assistant starts the Coop login, shows a MitID link, and
  finishes the login from the one address you paste after MitID. A re-login fills in the email or
  phone. If Coop's login answers in a way the email login does not expect, the dialog falls back to
  the paste-back login; if Coop cannot be reached, or the code exchange fails for now, it asks for
  the email again.
- The login also keeps Coop's login session and id token in the config entry, for a later silent
  re-login; nothing uses them yet.

### Changed

- Once Coop refuses the refresh, Home Assistant sends nothing to Coop until you log in again, also
  after a restart or a reload. Before, each restart sent the refused refresh token again.

## [0.3.3] - 2026-12-16

### Fixed

- A refresh that Coop answers with 200 but in a shape the integration cannot read no longer drops
  the new refresh token in that answer: it is stored, and the next read refreshes with it. Before,
  the login could end at the next refresh.
- A rejected refresh logs Coop's error text, up to 500 characters of each field, including the
  specific reason that the identity server adds after its generic text. Before, the log stopped at
  200 characters, before the reason.
- A refresh that cannot reach Coop, and a refresh started because a Coop service answered 401,
  are logged at warning level. A failed read names which failure it was, not only its kind.
- A pasted login address that ends an earlier login, not the current one, has its own message,
  which suggests opening the link in a private window. The reason a pasted address was refused is
  logged at debug level. The login's first step says what to paste when Coop remembers the login
  and goes straight to the final address.

## [0.3.2] - 2026-12-11

### Fixed

- Receipts whose lines differ from the total by up to 1.00 kr (while the till total still agrees)
  now return their parsed lines with a `warning` field instead of failing as unparsed, so small
  discrepancies in Coop's app view stay visible in the JSON.

## [0.3.1] - 2026-12-09

### Fixed

- When Coop refuses the login's refresh, or a refresh fails for now, Home Assistant's log says
  why: the answer's status and Coop's error. A refresh that succeeds is logged at info level.

## [0.3.0] - 2026-12-06

### Added

- A Last receipt sensor on the Coop device: the purchase time, with the store, the total and what
  was bought as attributes. Home Assistant's history keeps every attribute except the lines. It is
  read every 3 hours by default and on the refresh button.
- A receipt interval option: 3 hours by default, from 1 to 24.
- A Get receipts action: the latest 25 receipts, every receipt since a date, or one receipt with its
  lines, for scripts and Assist. Nothing is read until it is called.
- The MCP `list_receipts` tool takes `since`, a date, and answers every receipt since that day.

### Changed

- The refresh button reads the last receipt as well as the list.

## [0.2.0] - 2026-12-06

### Added

- The shared list in Home Assistant, as a to-do entity: it shows in the To-do lists dashboard and
  Home Assistant's own To-do list card. Add an item, tick it to mark it as shopped, untick it to
  put it back. Renaming and deleting are refused; nothing is ever deleted from the Coop list.
- A refresh button that reads the list at once.
- A read interval option: Home Assistant reads the list once an hour by default, 15 minutes at the
  least. Changes made through the MCP tools show on the dashboard with no extra call to Coop.
- Adding and ticking by voice through Assist; a voice request to remove an item is refused.

## [0.1.0] - 2026-12-05

### Added

- Setup in Home Assistant: log in to Coop with MitID in a desktop browser by pasting back each
  address the browser stops at, then pick the shared shopping list.
- Re-authentication, started by the owner, when Coop refuses the login.
- An MCP endpoint in Home Assistant, off until the owner creates its token in the options; the token
  is shown once and only its digest is kept.
- MCP tools for the shared shopping list: read it, add several items in one call, mark an item as
  shopped and put it back.
- MCP tools for the owner's receipts: list the latest receipts and read one, its lines and totals.
- English and Danish texts.
