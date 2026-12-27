# The daily refresh: implementation plan

**Issue:** [#56](https://github.com/thomas3650/coop/issues/56). **Spec:** [the daily refresh](../specs/2026-12-27-daily-refresh.md). The owner approved the
proposal and its release in the session, 2026-12-27; this plan lists its tasks and had no approval of its own.

- [x] The session: the daily refresh, a refused refresh that leaves the access token in use, the grace after a 401.
- [x] The integration: the refresh time and the refused refresh kept in the config entry; entries without them.
- [x] Offline tests, each new rule checked by breaking it.
- [x] Docs, decision D10, the changelog and the version.
- [ ] On the real Home Assistant, after the owner's next login: a refresh a day later, and a login past seven days.
