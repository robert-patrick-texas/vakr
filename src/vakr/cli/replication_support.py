"""The lifetime of a replication token, as a person types it (MPOS-006).

Dependencies:
    None.

Safety:
    Pure.

Example:
    >>> lifetime_days("90d"), lifetime_days(None)
    (90, None)
"""


def lifetime_days(text: str | None) -> int | None:
    """Parse ``--lifetime`` (``90d`` or ``90``).

    Args:
        text: As typed.

    Returns:
        int | None: Days, or ``None`` for the default.

    Raises:
        ValueError: If it is not a whole number of days.
    """
    if text is None:
        return None
    digits = text.strip().removesuffix("d")
    if not digits.isdigit():
        raise ValueError("--lifetime must be a number of days, such as 365d")
    return int(digits)
