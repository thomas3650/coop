"""Every top-level Markdown file in `docs/` (except `docs/README.md`) is linked from `docs/README.md`."""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_MD_LINK = re.compile(r"\]\(\s*(?:<([^>]+)>|([^)\s]+))(?:\s+\"[^\"]*\")?\s*\)")


def find_unlinked_docs(docs_dir: Path) -> list[str]:
    """Return sorted filenames of top-level `docs/*.md` files missing from `docs/README.md`."""
    readme = docs_dir / "README.md"
    assert readme.is_file(), f"Missing documentation map: {readme}"

    linked: set[str] = set()
    for match in _MD_LINK.finditer(readme.read_text(encoding="utf-8")):
        target = (match.group(1) or match.group(2)).partition("#")[0].removeprefix("./")
        linked.add(target)

    top_level = sorted(
        path.name for path in docs_dir.glob("*.md") if path.is_file() and path.name != "README.md"
    )
    return [name for name in top_level if name not in linked]


def test_docs_map_lists_every_top_level_doc() -> None:
    missing = find_unlinked_docs(_ROOT / "docs")

    assert missing == [], f"Top-level docs missing from docs/README.md: {', '.join(missing)}"


def test_find_unlinked_docs_reports_missing_file(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "README.md").write_text("[Alpha](alpha.md)\n", encoding="utf-8")
    (docs / "alpha.md").write_text("# Alpha\n", encoding="utf-8")
    (docs / "beta.md").write_text("# Beta\n", encoding="utf-8")

    assert find_unlinked_docs(docs) == ["beta.md"]


def test_find_unlinked_docs_passes_when_all_linked(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "README.md").write_text(
        "[Alpha](alpha.md#section)\n[Beta](./beta.md)\n", encoding="utf-8"
    )
    (docs / "alpha.md").write_text("# Alpha\n", encoding="utf-8")
    (docs / "beta.md").write_text("# Beta\n", encoding="utf-8")

    assert find_unlinked_docs(docs) == []
