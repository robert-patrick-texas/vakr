# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
r"""Tests for md2html_tables, which lays out tables too crowded for the page.

A decision record is only useful if it can be read: a table that scrolls
sideways hides its last columns, and its scrollbar is at the table's end
(DOCPUB-003). Each test renders a small Markdown table and reads the HTML.

Dependencies:
    pytest: Test runner; ``tmp_path`` holds the one page of each test.
    md2html_render: Renders the page, which lays out its tables.

Safety considerations:
    Tests only write beneath ``tmp_path`` and never access the network.

Example:
    $ uv run --with pytest==9.2.0 --with markdown-it-py==4.2.0 \\
        --with mdit-py-plugins==0.6.1 pytest tools/md2html
"""

from pathlib import Path

from md2html_render import make_parser, render_page

LONG = "One thing was decided, and this says at length why. " * 30


def table(head: str, *rows: str) -> str:
    """Write a Markdown table from its rows, with cells split by a bar.

    Args:
        head (str): The column names.
        *rows (str): The other rows.

    Returns:
        str: The table, between blank lines.

    Raises:
        None.
    """
    rule = "|".join("---" for _ in head.split("|"))
    return "\n".join(["", *(f"| {row} |" for row in (head, rule, *rows)), "", ""])


def render(tmp_path: Path, text: str) -> str:
    """Render one Markdown page and return its HTML.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.
        text (str): The page's Markdown.

    Returns:
        str: The page's body.

    Raises:
        OSError: If the page cannot be written.
    """
    (tmp_path / "page.md").write_text(text, encoding="utf-8")
    return render_page(make_parser(), "page.md", tmp_path, None).body


def test_a_table_with_long_cells_becomes_one_column(tmp_path: Path) -> None:
    """DOCPUB-003: each row is one cell: the name, the short facts, then the text.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    body = render(
        tmp_path,
        table(
            "ID|Proposal|Why|Built in",
            f"P-1|{LONG}|See [the page](page.md).|0.1.0",
            f"P-2|Short.|{LONG}|",
        ),
    )
    assert "<tr><th>ID · Proposal · Why · Built in</th></tr>" in body
    assert body.count("<td>") == 2
    assert '<strong>P-1</strong> <span class="fact"><b>Built in:</b> 0.1.0</span></p>' in body
    assert '<p><b>Why:</b> See <a href="page.html">the page</a>.</p>' in body
    # The empty cell of the second row leaves no label behind.
    assert "<strong>P-2</strong></p>\n<p><b>Proposal:</b> Short.</p>" in body


def test_a_name_and_its_text_share_a_paragraph(tmp_path: Path) -> None:
    """DOCPUB-003: with two columns the text follows the name and has no label.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    body = render(tmp_path, table("ID|Decision", "D-01|Use SQLite.", f"D-02|{LONG}"))
    assert "<td><p><strong>D-01</strong> Use SQLite.</p></td>" in body


def test_a_table_that_fits_keeps_its_columns(tmp_path: Path) -> None:
    """DOCPUB-003: only an ID changes, to stay on one line.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    body = render(tmp_path, table("ID|Decision", "D-01|Use SQLite."))
    assert "<th>ID</th>\n<th>Decision</th>" in body
    assert '<td class="id">D-01</td>\n<td>Use SQLite.</td>' in body


def test_a_word_too_long_for_the_page_makes_a_table_one_column(tmp_path: Path) -> None:
    """DOCPUB-003: a table that would scroll sideways never does.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    path = "a_long_name_" * 5
    body = render(tmp_path, table("Code|Test", f"`{path}`|`{path}`"))
    assert 'class="items"' in body


def test_tables_with_the_same_columns_are_shown_alike(tmp_path: Path) -> None:
    """DOCPUB-003: one crowded table turns the others of its kind on the page.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    page = (
        table("Option|Meaning", "a|Short.")
        + table("Option|Meaning", f"b|{LONG}")
        + table("Key|Meaning", "c|Short.")
    )
    body = render(tmp_path, page)
    assert body.count('class="items"') == 2
    assert "<th>Key</th>" in body


def test_a_wide_table_of_figures_keeps_its_columns(tmp_path: Path) -> None:
    """DOCPUB-003: figures are compared across a row, so the type gets smaller.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    body = render(tmp_path, table("|".join(["milliseconds"] * 12), "|".join(["1.5"] * 12)))
    assert '<table class="figures">' in body
    assert body.count("<td>") == 12


def test_a_table_written_as_one_column_is_left_as_written(tmp_path: Path) -> None:
    """DOCPUB-003: long rows of one column are never bold, and only take the look.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    body = render(tmp_path, table("ID · Decision", f"**D-01** {LONG}"))
    assert '<table class="items">' in body
    assert "<td><strong>D-01</strong> One thing" in body


def test_a_column_name_is_escaped(tmp_path: Path) -> None:
    """DOCPUB-003: a name used as a label is text, never markup.

    Args:
        tmp_path (Path): Per-test temporary directory from pytest.

    Returns:
        None.

    Raises:
        None.
    """
    body = render(tmp_path, table("ID|`<b>`|Text", f"D-01|x|{LONG}"))
    assert "<b>&lt;b&gt;:</b> x" in body
