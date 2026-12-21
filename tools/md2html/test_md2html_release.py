# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Tests for md2html's ``--release``: each page's footer names the release (VER-001).

A project passes its version on the command line, so the tool never reads
the project's files (portable tools, blueprint 29). The value is text from
the command line and is escaped like any other.

Dependencies:
    pytest: Test runner; ``tmp_path`` isolates the files.
    md2html: Module under test; pytest adds this directory to ``sys.path``.

Safety considerations:
    Tests only write beneath ``tmp_path`` and never access the network.

Example:
    $ uv run pytest tools/md2html/test_md2html_release.py
"""

from pathlib import Path

import md2html


def _footer(tmp_path: Path, *args: str) -> tuple[str, str]:
    """Build a two-page site and return the footers of a page and of the listing.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.
        *args (str): Options after SRC_DIR and OUT_DIR.

    Returns:
        tuple[str, str]: The footer of ``guide.html`` and of ``all-docs.html``.

    Raises:
        AssertionError: If the build fails.
    """
    (tmp_path / ".git").mkdir(parents=True)
    (tmp_path / "guide.md").write_text("# Guide\n", encoding="utf-8")
    assert md2html.main([str(tmp_path), str(tmp_path / "out"), *args]) == 0
    texts = [(tmp_path / "out" / name).read_text(encoding="utf-8")
             for name in ("guide.html", "all-docs.html")]  # fmt: skip
    footers = [text.split("<footer>")[1].split("</footer>")[0] for text in texts]
    return footers[0], footers[1]


def test_ver001_the_footer_names_the_release_beside_the_source(tmp_path: Path) -> None:
    """VER-001: ``Release 1.2.3 · Source: ...`` on a page; the listing names the release.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        AssertionError: If a footer differs.
    """
    repo = ["--repo-url", "https://github.com/o/r", "--branch", "main"]
    page, listing = _footer(tmp_path, *repo, "--release", "1.2.3")
    blob = "https://github.com/o/r/blob/main/guide.md"
    assert page == f'Release 1.2.3 · Source: <a href="{blob}">guide.md</a>'
    assert listing == "Release 1.2.3"


def test_ver001_without_a_release_the_footer_is_as_before_and_text_is_escaped(
    tmp_path: Path,
) -> None:
    """VER-001: no option, no release; a value from the command line is escaped.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        AssertionError: If a footer differs.
    """
    assert _footer(tmp_path / "a") == ("Source: guide.md", "")
    assert _footer(tmp_path / "b", "--release", "<b>1</b>")[1] == "Release &lt;b&gt;1&lt;/b&gt;"
