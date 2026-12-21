# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Decide whether an SPDX licence expression passes the allow list (QG-008, E.52).

Each package names its licence as an SPDX expression, such as ``MIT`` or
``(Apache-2.0 OR BSD-3-Clause)``. Package metadata is untrusted text, so
only a well-formed expression can pass: free text such as ``MIT License`` or
``GPL-3.0-only and MIT`` fails, and a person decides it. The npm check
(``web/scripts/check-licenses.js``) applies the same rule, and both tests
read the cases in ``expression-cases.json``.

Dependencies:
    re: The shape of a licence ID.

Safety:
    Pure: it reads nothing and writes nothing.

Example:
    >>> allowed("MIT License", frozenset({"MIT"}))
    False
"""

import re

LICENCE_ID = re.compile(r"[A-Za-z0-9.+-]+")
"""The characters of an SPDX licence ID, such as ``BSD-3-Clause`` or ``LicenseRef-x``."""
OPERATORS = frozenset({"AND", "OR", "WITH"})
"""Words that are never a licence ID, in any case."""


def allowed(expression: str | None, accepted: frozenset[str]) -> bool:
    """Decide whether an SPDX expression passes, by the rule the npm check applies too.

    Only a well-formed expression can pass: licence IDs joined by ``AND`` or
    ``OR``, with balanced parentheses. Every term accepted passes; so does a
    choice (``OR`` only) with one accepted term. An ``AND`` with a refused
    term fails, and so do ``WITH`` and free text: a person decides those.

    Args:
        expression: Such as ``MIT`` or ``(Apache-2.0 OR BSD-3-Clause)``.
        accepted: Accepted licence identifiers.

    Returns:
        bool: True when the expression passes.

    Raises:
        None
    """
    text = expression or ""
    terms, operators = _parts(text)
    if not _well_formed(text, terms, operators):
        return False
    if all(term in accepted for term in terms):
        return True
    return "AND" not in operators and any(term in accepted for term in terms)


def well_formed(expression: str) -> bool:
    """Say whether text is an SPDX expression, by the rule ``allowed`` applies.

    Args:
        expression: Such as ``MIT`` or a ``License`` field such as ``MIT License``.

    Returns:
        bool: True for licence IDs joined by ``AND`` or ``OR``, in balanced parentheses.

    Raises:
        None
    """
    return _well_formed(expression, *_parts(expression))


def _parts(text: str) -> tuple[list[str], list[str]]:
    """Split an expression into its terms and the operators between them.

    Args:
        text: The expression.

    Returns:
        tuple[list[str], list[str]]: The tokens at even places, and those at odd places.

    Raises:
        None
    """
    tokens = text.replace("(", " ").replace(")", " ").split()
    return tokens[::2], tokens[1::2]


def _well_formed(text: str, terms: list[str], operators: list[str]) -> bool:
    """Say whether an expression is IDs joined by ``AND`` or ``OR``, in balanced parentheses.

    Args:
        text: The whole expression.
        terms: Its tokens at even places, which must be licence IDs.
        operators: Its tokens at odd places, which must be ``AND`` or ``OR``.

    Returns:
        bool: False for free text such as ``MIT License`` or ``GPL and MIT``.

    Raises:
        None
    """
    depth = 0
    for ch in text:
        depth += (ch == "(") - (ch == ")")
        if depth < 0:
            return False
    return (
        depth == 0
        and len(terms) == len(operators) + 1
        and all(op in {"AND", "OR"} for op in operators)
        and all(LICENCE_ID.fullmatch(t) and t.upper() not in OPERATORS for t in terms)
    )
