# Capturing the Coop app's traffic

How to decrypt and read the Coop app's own HTTPS, so `docs/api.md` can turn its
inferred entries into measured ones. A how-to; what a given run showed is a dated
file in [`research/`](research/README.md).

## The recipe is the owner's other two repos'; the deltas are here

The emulator rig — a rooted Android 14 emulator, mitmproxy in WireGuard mode, the
mitmproxy CA as a system certificate, the WireGuard client config — is
`docs/reverse-engineering.md` in the owner's `nortecgo` repo, and the Chrome trap
below is from the same file in `nota_music_provider`. Read those for the one-time
install and the mechanics. What follows is only what Coop does differently.

| # | Delta | Detail |
|---|---|---|
| 1 | **Its own emulator** | A new Android 14 emulator named `coop`, from the same `google_apis` arm64 image as `nortec`. The `nortec` emulator stays untouched. |
| 2 | **A split bundle, from the owner's phone** | Four APK files pulled from the owner's phone, installed with `adb install-multiple`. Their version and SHA-256 go in the run's research file. `.gitignore` covers APK files and a `decompiled/` folder; the decompiled source goes in a `decompiled/` folder or outside the repo, and is never committed. |
| 3 | **No Frida** | With the system CA alone, the capture decrypted every call its own HTTP client made ([capture](research/2026-12-05-first-capture.md#the-rig)). |
| 4 | **The Chrome trap, in a Chrome tab** | The login page runs in the app's web view, which trusts the system CA. MitID opens in a Chrome tab, and Chrome rejects the mitmproxy CA. A Chrome command-line flag on the emulator, `--ignore-certificate-errors-spki-list` with the CA's public-key hash in `/data/local/tmp/chrome-command-line`, makes it accept it; force-stop Chrome after writing it. |
| 5 | **The captures stay out of git** | `mitmdump` writes to `.captures/`, which is git-ignored. Every flow is scrubbed ([redaction](api-standard.md#redaction)) and read by hand before anything derived from it is committed. |

## Only what the app does

The capture records the app used normally and nothing more; the rule, and what
it rules out, is [`AGENTS.md`, Live requests](../AGENTS.md#live-requests). The
questions the capture must answer are in the
[spec](superpowers/specs/2026-10-20-coop-shopping-list-design.md#2-the-capture--the-gono-go-gate).

## The session is supervised

| Step | Who |
|---|---|
| Meet the one-session precondition of [`AGENTS.md`, Live requests](../AGENTS.md#live-requests): the integration on the owner's real Home Assistant stopped, if it is running | the owner, or the agent on the owner's yes |
| Type the Coop login on the emulator; nothing automates it | the owner |
| Add one item of the owner's own, mark it as shopped, put it back — nothing else | the owner |
| Check that the phone is still logged in | the owner |
