"""A count with its noun, for a message that a person reads (UI-011).

Dependencies:
    None.

Safety:
    Pure.

Example:
    >>> counted(1, "device"), counted(2, "device"), counted(0, "site")
    ('1 device', '2 devices', '0 sites')
    >>> counted(1, "reply"), counted(2, "reply"), counted(2, "day")
    ('1 reply', '2 replies', '2 days')
"""


def counted(count: int, noun: str) -> str:
    """Say a count with its noun.

    Args:
        count: How many.
        noun: The noun in the singular: one that takes an ``s``, or ``ies`` for its ``y``.

    Returns:
        str: Such as ``1 device`` or ``2 devices``.

    Raises:
        None
    """
    if count == 1:
        return f"{count} {noun}"
    if noun.endswith("y") and noun[-2:-1] not in tuple("aeiou"):
        return f"{count} {noun[:-1]}ies"
    return f"{count} {noun}s"
