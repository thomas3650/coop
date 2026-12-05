"""The secret-scan command in `docs/api-standard.md` catches unmasked secrets and passes masked ones.

Synthetic values are assembled at runtime so no literal in this file has the shape of a
real credential.
"""

import re
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_API_STANDARD = _ROOT / "docs" / "api-standard.md"
_API_DOC = _ROOT / "docs" / "api.md"
_RESEARCH = _ROOT / "docs" / "research"
_COMMAND_RE = re.compile(r"`grep -rnEi '([^']+)' docs/api\.md docs/research \| grep -vE '([^']+)'`")


def _scan_command() -> re.Match[str]:
    text = _API_STANDARD.read_text(encoding="utf-8")
    match = _COMMAND_RE.search(text)
    assert match is not None, (
        "Checklist item 8 grep -rnEi command not found in docs/api-standard.md"
    )
    return match


def _scan_pattern() -> str:
    return _scan_command().group(1)


def _exemption() -> re.Pattern[str]:
    return re.compile(_scan_command().group(2))


def _grep_matches(pattern: str, line: str) -> bool:
    result = subprocess.run(  # noqa: S603 -- fixed grep argv in test
        ["grep", "-Ei", pattern],  # noqa: S607 -- grep on PATH
        input=f"{line}\n",
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode in {0, 1}, result.stderr
    return result.returncode == 0


def test_api_doc_passes_the_secret_scan() -> None:
    pattern = _scan_pattern()
    compiled = re.compile(pattern, re.IGNORECASE)
    text = _API_DOC.read_text(encoding="utf-8")
    hits = [
        f"{number}: {line}"
        for number, line in enumerate(text.splitlines(), start=1)
        if compiled.search(line)
    ]
    assert hits == []
    assert not _grep_matches(pattern, text)


def test_research_notes_pass_the_secret_scan() -> None:
    compiled = re.compile(_scan_pattern(), re.IGNORECASE)
    exemption = _exemption()
    hits = []
    for path in sorted(_RESEARCH.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(_ROOT).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            row = f"{relative}:{number}:{line}"
            if compiled.search(line) and not exemption.search(row):
                hits.append(row)
    assert hits == []


def test_exemption_passes_only_an_apk_hash_row() -> None:
    exemption = _exemption()
    digest = "0123456789abcdef" * 4
    assert exemption.search(f"docs/research/n.md:3:| `base.apk` | `{digest}` |")
    assert not exemption.search(f"docs/research/n.md:3:| `token` | `{digest}` |")
    assert not exemption.search(f"docs/api.md:3:| `base.apk` | `{digest}` |")
    assert not exemption.search(f"docs/research/n.md:3:| `base.apk` | `{digest}` | x |")


@pytest.mark.parametrize(
    "sample",
    [
        "eyJ" + "hbGciOiJSUzI1NiJ9.eyJzdWIiOiJ4In0",
        "0123456789abcdef" * 2,
        "123e4567-e89b-12d3-a456-" + "426614174000",
        "some.one" + "@example.dk",
        "+45 12 34 " + "56 78",
        "+451234" + "5678",
        "0045-12-34-" + "56-78",
        "cpr 0101" + "90-1234",
        "ory_at_" + "AbCdEfGh123.xYz",
        '["token", "ory_rt_' + 'AbCdEfGh123"]',
        "idsrv.session=" + "abc123val",
        ".AspNetCore.Identity.Application=" + "def456val",
        "Cookie: " + "foo=bar",
        "Set-Cookie: " + "foo=bar",
        "Ocp-Apim-Subscription-Key: " + "sub123val",
        '["Set-Cookie", "' + 'foo=bar"]',
        '["Ocp-Apim-Subscription-Key", "' + 'sub123val"]',
        "Authorization: Bearer " + "opaque-tok",
        '{"header": "Bearer ' + 'opaque-tok"}',
        "refresh_token=" + "rt-val",
        "code=" + "c0de-val",
        '{"password": "' + 'pw-val"}',
        '{"refresh_token": "' + 'rt-val"}',
        '{"subscriptionKey": "' + 'sub-val"}',
        '{"memberNumber": 1234567}',
        '["code", "' + 'c0de-val"]',
    ],
)
def test_secret_scan_catches_unmasked_values(sample: str) -> None:
    pattern = _scan_pattern()
    assert re.search(pattern, sample, re.IGNORECASE) is not None
    assert _grep_matches(pattern, sample)


@pytest.mark.parametrize(
    "sample",
    [
        '{"password": "<redacted>", "refresh_token": "<token>", "id_token": "<JWT>", "memberNumber": "<id>"}',
        '{"subscriptionKey": "<redacted>", "statusCode": 200, "error_code": "invalid_grant", "token_type": "Bearer"}',
        '["Set-Cookie", "<redacted>"]',
        '["Ocp-Apim-Subscription-Key", "<redacted>"]',
        '["code", "<redacted>"]',
        "Cookie: <redacted>",
        "Set-Cookie: <redacted>",
        "Ocp-Apim-Subscription-Key: <redacted>",
        "Authorization: Bearer <token>",
        '{"Authorization": "Bearer <token>"}',
        "idsrv.session=<redacted>; .AspNetCore.Cookies=<redacted>",
        "code=<redacted>&refresh_token=<token>&error_code=400",
        "opaque, ory_at_\u2026 and ory_rt_\u2026",
        "captured 2026-12-05, version 26.12.0",
    ],
)
def test_secret_scan_ignores_masked_placeholders_and_harmless_fields(sample: str) -> None:
    pattern = _scan_pattern()
    assert re.search(pattern, sample, re.IGNORECASE) is None
    assert not _grep_matches(pattern, sample)
