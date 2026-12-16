# Research

Dated snapshots of what a live request or an experiment showed. They record what
was true on the day and are not kept up to date. One row per file.

| File | What it established |
|---|---|
| [`2026-10-20-app-26.12.0-static-read.md`](2026-10-20-app-26.12.0-static-read.md) | What the decompiled app 26.12.0 shows of the remote configuration, the OIDC login, the tokens and the shopping-list API, all inferred; the APK hashes and the decompiled class names for that version |
| [`2026-12-05-first-capture.md`](2026-12-05-first-capture.md) | What three supervised runs of app 26.12.0 showed on the wire: the MitID login, the tokens, the shopping-list calls measured, the receipts, and the verdict |
| [`2026-12-05-desktop-login.md`](2026-12-05-desktop-login.md) | The real login finished outside the app: a desktop browser and MitID on the phone, the hand-back addresses opened by hand, the code exchanged for an access and a refresh token, a read of the shared list with them; the verdict |
| [`2026-12-06-receipt-paging-static-read.md`](2026-12-06-receipt-paging-static-read.md) | How the decompiled app 26.12.0 pages through the receipt list, inferred; what the 2026-12-05 capture shows of its first page; a live run of four pages with the cursor; the class names for that version |
| [`2026-12-16-email-login-capture.md`](2026-12-16-email-login-capture.md) | What app 26.12.0 sent at a login by email and MitID, request by request, with no bot check and no anti-forgery token; and how it logged in again silently, from its own HTTP client, after Coop refused its refresh token eleven days after the login |
