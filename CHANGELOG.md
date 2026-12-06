# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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
