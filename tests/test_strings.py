"""The integration's texts render in Home Assistant's frontend."""

import json
from pathlib import Path

import pytest

COMPONENT = Path(__file__).parent.parent / "custom_components" / "coop_dk"
FILES = [COMPONENT / "strings.json", COMPONENT / "translations" / "en.json"]


def _texts(node: object) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [t for value in node.values() for t in _texts(value)]
    return []


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_angle_brackets(path: Path) -> None:
    """The frontend reads `<` as the start of a tag: an unclosed one shows a translation error."""
    offenders = [t for t in _texts(json.loads(path.read_text())) if "<" in t or ">" in t]
    assert offenders == []


def test_translation_matches_strings() -> None:
    assert json.loads(FILES[0].read_text()) == json.loads(FILES[1].read_text())
