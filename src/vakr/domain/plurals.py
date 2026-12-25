"""A count with its noun, for a message that a person reads (UI-011).

Dependencies:
    None.

Safety:
    Pure.

Example:
    >>> counted(1, "device"), counted(2, "device"), counted(0, "site")
    ('1 device', '2 devices', '0 sites')
"""


def counted(count: int, noun: str) -> str:
    """Say a count with its noun.

    Args:
        count: How many.
        noun: The noun in the singular, one that takes an ``s``.

    Returns:
        str: Such as ``1 device`` or ``2 devices``.

    Raises:
        None
    """
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
