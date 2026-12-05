# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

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
