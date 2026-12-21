# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Read the licence a Python package's metadata states (QG-008, E.52).

The licence check needs two readings of a package's core metadata: the SPDX
expression it states, which must pass the allow list, and what it says in
any words, which a person's declared entry records. PEP 639's
``License-Expression`` comes first; the older ``License`` field is free
text, so it counts as an expression only when it is short, on one line and
well formed; else the one licence classifier that names an SPDX licence.

Dependencies:
    importlib.metadata: The metadata type.
    sbom_spdx: The shape of an SPDX expression.

Safety:
    Pure: it reads the metadata it is given and nothing else.

Example:
    >>> from email.message import Message
    >>> meta = Message()
    >>> meta["License"] = "MIT License"
    >>> metadata_licence(meta), metadata_says(meta)
    (None, 'MIT License')
"""

from importlib import metadata

from sbom_spdx import well_formed

EXPRESSION_LIMIT = 200
"""Longest ``License`` field read as an SPDX expression; a longer one is licence text (E.52)."""
CLASSIFIERS = {
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
}
"""Trove classifiers that name one SPDX licence; "BSD License" names none, so it needs an entry."""


def metadata_licence(meta: metadata.PackageMetadata) -> str | None:
    """Return the licence a package's metadata states, as an SPDX expression.

    Args:
        meta: The package's core metadata.

    Returns:
        str | None: ``License-Expression`` (PEP 639); else a short one-line
        ``License`` field that is a well-formed expression; else the one
        licence classifier that names an SPDX licence; else None. So free text
        such as ``MIT License`` gives way to the classifier.

    Raises:
        None
    """
    expression = (meta.get("License-Expression") or "").strip()
    text = _field(meta)
    if expression:
        return expression
    return text if text and well_formed(text) else _classifier(meta)


def metadata_says(meta: metadata.PackageMetadata) -> str | None:
    """Return what a package's metadata says of its licence, in any words.

    Args:
        meta: The package's core metadata.

    Returns:
        str | None: ``License-Expression``; else a short one-line ``License``
        field as written; else the one classifier's SPDX licence; else None.

    Raises:
        None
    """
    return (meta.get("License-Expression") or "").strip() or _field(meta) or _classifier(meta)


def _field(meta: metadata.PackageMetadata) -> str | None:
    """Return the ``License`` field when it is short and on one line.

    Args:
        meta: The package's core metadata.

    Returns:
        str | None: The field; None when it is absent, or the licence's own text.

    Raises:
        None
    """
    text = (meta.get("License") or "").strip()
    return text if text and "\n" not in text and len(text) <= EXPRESSION_LIMIT else None


def _classifier(meta: metadata.PackageMetadata) -> str | None:
    """Return the SPDX licence of the package's one licence classifier.

    Args:
        meta: The package's core metadata.

    Returns:
        str | None: Its licence; None for none, several, or one that names none.

    Raises:
        None
    """
    classifiers = [c for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    return CLASSIFIERS.get(classifiers[0]) if len(classifiers) == 1 else None
