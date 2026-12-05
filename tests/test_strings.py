"""The integration's texts render in Home Assistant's frontend."""

import json
import re
from pathlib import Path

import pytest

COMPONENT = Path(__file__).parent.parent / "custom_components" / "coop_dk"
STRINGS = COMPONENT / "strings.json"
ENGLISH = COMPONENT / "translations" / "en.json"
DANISH = COMPONENT / "translations" / "da.json"
FILES = [STRINGS, ENGLISH, DANISH]

# What must survive translation unchanged: placeholders, link targets and code spans.
_KEPT = re.compile(r"\{[a-z_]+\}|\]\([^)]*\)|`[^`]*`")


def _texts(node: object) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [t for value in node.values() for t in _texts(value)]
    return []


def _leaves(node: object, path: str = "") -> dict[str, str]:
    if isinstance(node, dict):
        return {
            k: v for key, value in node.items() for k, v in _leaves(value, f"{path}/{key}").items()
        }
    assert isinstance(node, str), path
    return {path: node}


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_angle_brackets(path: Path) -> None:
    """The frontend reads `<` as the start of a tag: an unclosed one shows a translation error."""
    offenders = [t for t in _texts(json.loads(path.read_text())) if "<" in t or ">" in t]
    assert offenders == []


def test_translation_matches_strings() -> None:
    assert json.loads(STRINGS.read_text()) == json.loads(ENGLISH.read_text())


def test_danish_has_every_text_with_its_placeholders_links_and_code() -> None:
    english = _leaves(json.loads(STRINGS.read_text()))
    danish = _leaves(json.loads(DANISH.read_text()))
    assert danish.keys() == english.keys()
    for key, text in english.items():
        assert sorted(_KEPT.findall(danish[key])) == sorted(_KEPT.findall(text)), key
    assert danish != english
