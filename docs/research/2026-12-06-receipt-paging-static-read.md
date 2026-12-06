# Receipt list paging in the Coop app 26.12.0 — 2026-12-06

A read of the decompiled Android app, `dk.coop.coopplus` 26.12.0, to answer how the app asks for
the receipt list's next page (Unknown 9 in [`api.md`](../api.md)). Nothing contacted Coop's
servers for the read, so the app's paging is **inferred**; the header finding is **measured** from
the existing capture, and a live run of this project's own calls is **measured** below ([`api-standard.md`](../api-standard.md), Status markers).

## The APK

The same build as the [first static read](2026-10-20-app-26.12.0-static-read.md#the-apk): the
`base.apk` read here has the SHA-256 that note records.
Decompiled with jadx, `jadx --no-res --no-imports -d <out> base.apk`, into a folder outside the
repo; 275 decompilation errors, as before.

## What the code shows

Class names are the jadx names in the default package; they change with every build.

| Finding | Where |
|---|---|
| The list call is a `GET` of `v1/receipt/list` with two query parameters, `limit` (an integer) and `cursor` (a string that may be null, which Retrofit leaves out of the URL) | `xia` |
| The answer is read into the app's fields `items` and `nextCursor`; the wire key of the list is `receipts` (measured, below). The serializer lists `nextCursor` as a required key, so it may come as an explicit null | `mia`, `jia` |
| The pager asks with `limit` 25 and its stored cursor, which starts empty; after each page it stores the answer's `nextCursor` and stops when that is null | `uo3` |
| The call is annotated with the header `X-ActionName: getReceipts` | `xia` |

## What the capture shows

The 2026-12-05 capture holds one receipt list call, the first page
([first capture](2026-12-05-first-capture.md)). The export keeps every header and masks only values. Its request carried four headers, `Accept-Language`,
`User-Agent`, `Authorization` and `Accept-Encoding`, and the query key `limit` alone. So the
annotated `X-ActionName` did not reach the wire for that call (measured beats inferred). Its
answer held the key `receipts` with 25 receipts and a `nextCursor` of 13 characters drawn from letters, digits and
`+/=_.:-`.

## The live run

On the owner's yes, with the integration on the owner's Home Assistant stopped, a throwaway script
logged in through the paste-back login (the browser was still signed in to Coop, so no MitID step
came) and read the list with the client's own headers: the first page without a cursor, then three
more, each with the page before's `nextCursor`, 2 seconds apart. Measured 2026-12-06, this
project's call, not the app's:

| Page | Answer | Receipts | Oldest receipt on the page | `nextCursor` |
|---|---|---|---|---|
| 1 | 200 | 25 | about a month back | present |
| 2 | 200 | 25 | older than page 1's | present |
| 3 | 200 | 25 | older than page 2's | present |
| 4 | 200 | 25 | about five months back | present |

No receipt page was read, and the tokens were never written down. Each answer took under a tenth of
a second.

## Not settled

- Whether the last page leaves `nextCursor` out or sends null: four pages did not reach it.
- How far back the list goes.
- Whether the app's own later-page calls carry headers its first one did not.
