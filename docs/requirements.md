# Requirements

The target state — how the system is meant to work, not a description of today's
code. Where the code differs, the requirement stands; what is deferred and why is
the "Not in this phase" section of the current spec under `docs/superpowers/specs/`.
What will not be built lives in [`decisions.md`](decisions.md).

Each requirement is a short user story with an anchor:
`- <a id="r-area-1"></a>**R-AREA-1** As a <persona>, I <get what>, so <why>.`

**Personas:** [the owner](domain-language.md#dl-owner) holds the Coop login the
integration uses and sets it up; a **family member at home** uses the shopping
list on the Home Assistant dashboard.

The detail behind each story is the phase 1 spec's
[Goals](superpowers/specs/2026-10-20-coop-shopping-list-design.md#goals); not
restated here.

## The list

- <a id="r-list-1"></a>**R-LIST-1** As the owner, Home Assistant shows the one [shared list](domain-language.md#dl-shared-list) and ignores any other list on the account, so the dashboard is the family's list and nothing else.
- <a id="r-list-2"></a>**R-LIST-2** As a family member at home, I see the open items and the items in [Indkøbte varer](domain-language.md#dl-indkobte-varer), so I know what is still to buy without picking up a phone.
- <a id="r-list-3"></a>**R-LIST-3** As a family member at home, I add an item as free text, and it lands on the list with quantity 1, so I can note what we are out of the moment I see it.
- <a id="r-list-4"></a>**R-LIST-4** As a family member at home, ticking an item [marks it as shopped](domain-language.md#dl-mark-as-shopped): it moves to Indkøbte varer exactly as ticking it in the app does, so the app and the dashboard agree.
- <a id="r-list-5"></a>**R-LIST-5** As a family member at home, unticking an item in Indkøbte varer [puts it back](domain-language.md#dl-put-back) on the list, so a tick by mistake costs nothing.
- <a id="r-list-6"></a>**R-LIST-6** As the owner, Home Assistant never deletes an item — not even one added by mistake — and never clears Indkøbte varer; marking as shopped is the only way an item leaves the list from Home Assistant, so nothing the family wrote is lost from the dashboard.
- <a id="r-list-7"></a>**R-LIST-7** As a family member at home, the list is re-read once an hour and when I press the refresh button on the dashboard, so what I see is recent without anyone opening the app.
- <a id="r-list-8"></a>**R-LIST-8** As a family member at home, I add an item or tick one by voice through Assist, and a voice request to remove an item changes nothing on the list, so the list can be kept hands-free without anything the family wrote being lost.

## Setup

- <a id="r-setup-1"></a>**R-SETUP-1** As the owner, the integration uses my own Coop login, set up through a login I start in Home Assistant and approve with MitID on my phone. When Coop refuses the refresh, Home Assistant tries one silent re-login, as the app does, and only if that fails does a re-login I start ask for my phone again ([login flow](superpowers/specs/2026-12-16-login-flow.md)).
- <a id="r-setup-2"></a>**R-SETUP-2** As the owner, I install the integration as a HACS custom repository on my Home Assistant, so it updates the way my other custom integrations do.
- <a id="r-setup-3"></a>**R-SETUP-3** As the owner, a login or a re-login takes my email or phone, filled in from last time, one MitID approval and one pasted address ([login flow](superpowers/specs/2026-12-16-login-flow.md)).

## Agents

- <a id="r-mcp-1"></a>**R-MCP-1** As the owner, an agent I connect — an App inside my Home Assistant, a terminal on my own machine, or Claude in the cloud — reads the shared list, adds one or more items, marks one as shopped and puts one back through an MCP server on my Home Assistant, on the same Coop login and the same list as the dashboard, so I can hand the shopping list to an agent.
- <a id="r-mcp-2"></a>**R-MCP-2** As the owner, an agent's token for the MCP server reaches the shared list and my receipts and nothing else in my house, and I can replace or remove it, so a leaked token costs at most the shopping list and what the receipts show.
- <a id="r-mcp-3"></a>**R-MCP-3** As the owner, Home Assistant calls Coop only when an agent asks, never in the background; several items go in one call, a receipt is fetched once, and no agent can delete an item or clear Indkøbte varer, so a confused agent cannot get my account locked or lose what the family wrote.

## Receipts

- <a id="r-receipt-1"></a>**R-RECEIPT-1** As the owner, an agent reads my latest 25 Coop receipts, or every receipt since a date — when, where and the total — and one receipt's lines with their quantities, prices and discounts, so it can tell me what we bought and what it cost.
- <a id="r-receipt-2"></a>**R-RECEIPT-2** As the owner, an agent gets only a receipt's purchase details: never my member number, a transaction or receipt number, how I paid, or the store's address, so the MCP token exposes no more of me than my shopping.
- <a id="r-receipt-3"></a>**R-RECEIPT-3** As the owner, a receipt whose till total disagrees or whose lines differ from the total by more than 1.00 kr is reported as unparsed with no lines, never guessed; a smaller line-sum mismatch (up to 1.00 kr, while the till total agrees) still returns the lines with a warning so the discrepancy is visible.
- <a id="r-receipt-4"></a>**R-RECEIPT-4** As the owner, a Home Assistant action returns my receipts — the latest 25, every receipt since a date, or one receipt with its lines — so a script or Assist can answer what we bought.
- <a id="r-receipt-5"></a>**R-RECEIPT-5** As the owner, a dashboard shows my last receipt — when, where, the total and what was bought — without the lines filling Home Assistant's history.

## The account

- <a id="r-account-1"></a>**R-ACCOUNT-1** As the owner, nothing this project builds or runs gives Coop a reason to lock my account ([anti-goals](superpowers/specs/2026-10-20-coop-shopping-list-design.md#anti-goals)).
- <a id="r-account-2"></a>**R-ACCOUNT-2** As the owner, one Home Assistant holds my Coop login at a time, so a dev Home Assistant and my real one never fight over it.
- <a id="r-account-3"></a>**R-ACCOUNT-3** As the owner, no token, password, member number, name, address or list content ever reaches a commit, so the public repo carries nothing of mine.

## The repo

- <a id="r-repo-1"></a>**R-REPO-1** As the owner, the Coop API client and the integration live in one public GitHub repo from the first commit, the client bundled inside the integration at release, with dependency updates and a release pipeline HACS can see, so one place holds the whole thing.
- <a id="r-repo-2"></a>**R-REPO-2** As the owner, each feature is tried in a local Home Assistant through the Chrome browser before it is called done, so "done" means seen working, as in my other two repos.
- <a id="r-repo-3"></a>**R-REPO-3** As the owner, the Coop API is documented in a reference of its own, every entry following [the entry standard](api-standard.md), so what the API does is read, not re-derived.
- <a id="r-repo-4"></a>**R-REPO-4** As the owner, the docs describe how things behave and never name this repo's code, so a doc stays true when the code is reorganised.
