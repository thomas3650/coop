"""Tests for scripts/check_links.py."""

from pathlib import Path

import check_links


def test_catches_broken_link_and_broken_anchor(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/target.md").write_text("# Real Heading\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "[missing](docs/nope.md)\n[bad anchor](docs/target.md#wrong)\n",
        encoding="utf-8",
    )

    problems = check_links.check(tmp_path)

    assert len(problems) == 2
    assert any("docs/nope.md" in p for p in problems)
    assert any("#wrong" in p for p in problems)


def test_catches_broken_at_includes(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text(
        "@docs/missing-import.md\n@[Missing Link](docs/missing-at-link.md)\n",
        encoding="utf-8",
    )

    problems = check_links.check(tmp_path)

    assert len(problems) == 2
    assert any("docs/missing-import.md" in p for p in problems)
    assert any("docs/missing-at-link.md" in p for p in problems)


def test_passes_on_valid_links_anchors_and_includes(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/guide.md").write_text(
        '# Guide\n\n<a id="custom-id"></a>\n## Sub Section\n',
        encoding="utf-8",
    )
    (tmp_path / "AGENTS.md").write_text(
        "@docs/guide.md\n"
        "@[Guide](docs/guide.md#sub-section)\n"
        "[Anchor](docs/guide.md#custom-id)\n"
        "[External](https://example.invalid/not-fetched)\n"
        "```markdown\n[ignored](docs/nonexistent.md)\n@docs/also-ignored.md\n```\n",
        encoding="utf-8",
    )

    assert check_links.check(tmp_path) == []


def test_skips_superpowers_research_and_archive_docs(tmp_path: Path) -> None:
    for folder in ("superpowers/plans", "research", "archive"):
        path = tmp_path / "docs" / folder / "old.md"
        path.parent.mkdir(parents=True)
        path.write_text("[broken](does-not-exist.md)\n", encoding="utf-8")

    assert check_links.check(tmp_path) == []
