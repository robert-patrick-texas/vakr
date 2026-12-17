r"""Value-changing migration operations: value maps, unit scaling, conversion, splits, fills.

Releases sometimes change what a setting means rather than where it lives:
an enum value is renamed, seconds become milliseconds, or an integer becomes
a duration string. These operations rewrite such values in place, keeping
the key's inline comment (CFGM-002).

Dependencies:
    tree: Locating keys in ``tomlkit`` documents.
    values: Duration parsing to check converted values.

Safety:
    Error messages name the key and the conversion, never the value.

Example:
    >>> import tomlkit
    >>> doc = tomlkit.parse("[poll]\ntimeout = 2  # seconds\n")
    >>> transform(doc, {"key": "poll.timeout"}, lambda v: scaled(v, 1000))
    >>> doc.as_string()
    '[poll]\ntimeout = 2000  # seconds\n'
"""

from collections.abc import Callable, Mapping
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from .tree import Node, locate, move_key, plain, set_after
from .values import parse_duration


class TransformError(ValueError):
    """A present value could not be transformed."""


def transform(root: Node, params: Mapping[str, Any], change: Callable[[Any], Any]) -> None:
    """Replace a present value with ``change(value)``, keeping its inline comment.

    Args:
        root: Document or table.
        params: ``key`` plus transform parameters.
        change: Function of the plain value; raises ``ValueError`` or
            ``TypeError`` when the value cannot be transformed.

    Returns:
        None

    Raises:
        TransformError: If ``change`` rejects the value.
    """
    found = locate(root, params["key"])
    if found is None:
        return
    parent, leaf = found
    try:
        parent[leaf] = change(plain(parent[leaf]))
    except (ValueError, TypeError) as exc:
        raise TransformError(f"{params['key']}: {exc}") from exc


def mapped(value: Any, mapping: Mapping[str, Any]) -> Any:
    """Translate a renamed enum value; other values pass through.

    Args:
        value: Current value.
        mapping: Old value to new value.

    Returns:
        Any: The mapped value, or ``value`` when it has no mapping.

    Raises:
        None
    """
    return mapping.get(value, value) if isinstance(value, str) else value


def scaled(value: Any, factor: float, decimals: int | None = None) -> Any:
    """Multiply a number for a unit change, keeping integers integral when exact.

    Args:
        value: Current value.
        factor: Multiplier, such as ``1000`` for seconds to milliseconds.
        decimals: Decimals to keep, as ``rounded`` does; ``None`` keeps all.

    Returns:
        Any: The scaled number.

    Raises:
        TypeError: If ``value`` is not a number.
        ValueError: If the result cannot be rounded, such as infinity.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("expected a number to scale")
    if decimals is not None:
        # str() gives the digits the operator wrote: 1.545, not 1.54499999999999992895.
        return rounded(Decimal(str(value)) * Decimal(str(factor)), decimals)
    result = value * factor
    return int(result) if isinstance(value, int) and float(result).is_integer() else result


def rounded(exact: Decimal, decimals: int) -> int | float:
    """Round half up; a positive number never becomes 0 but the smallest step.

    A rate too small to show must not read as "no rate" (missing data is
    never zero, and neither is the reverse).

    Args:
        exact: The number.
        decimals: Decimals to keep.

    Returns:
        int | float: The rounded number; an ``int`` for no decimals.

    Raises:
        ValueError: If the number is not finite or has too many digits.
    """
    step = Decimal(1).scaleb(-decimals)
    try:
        result = exact.quantize(step, ROUND_HALF_UP)
        result = step if exact > 0 and not result else result
    except InvalidOperation:
        raise ValueError("number out of range for rounding") from None
    return float(result) if decimals else int(result)


def converted(value: Any, params: Mapping[str, Any]) -> Any:
    """Change a value's type, for example integer seconds to a duration string.

    Args:
        value: Current value.
        params: ``to`` (``str``, ``int``, ``float``, ``duration``, ``list``),
            optional ``unit`` for durations and ``separator`` for lists.

    Returns:
        Any: The converted value.

    Raises:
        TypeError: If the value cannot be converted.
        ValueError: If a value does not parse as the target type.
    """
    target = params["to"]
    if target == "list":
        return _as_list(value, params.get("separator"))
    if isinstance(value, list | dict | bool):
        raise TypeError(f"cannot convert this value to {target}")
    if target == "duration":
        if not isinstance(value, str) and int(value) != value:
            raise ValueError("only whole numbers convert to a duration")
        text = value if isinstance(value, str) else f"{int(value)}{params.get('unit', 's')}"
        parse_duration(text)
        return text
    return {"str": str, "int": int, "float": float}[target](value)


def split(root: Node, params: Mapping[str, Any]) -> None:
    """Split one key into several, by separator or by copying the value.

    The first new key takes the old one's place and comment; the others
    follow it.

    Args:
        root: Document or table.
        params: ``from``, ``into`` (list of keys), optional ``separator``.

    Returns:
        None

    Raises:
        TransformError: If the value does not split into exactly one part
            per target, or a target is already set.
    """
    found = locate(root, params["from"])
    if found is None:
        return
    parent, leaf = found
    value, targets = plain(parent[leaf]), list(params["into"])
    parts = [value] * len(targets)
    if (separator := params.get("separator")) is not None:
        pieces = value.split(separator, len(targets) - 1) if isinstance(value, str) else []
        if len(pieces) != len(targets):
            raise TransformError(f"{params['from']}: cannot split into {len(targets)} parts")
        parts = [piece.strip() for piece in pieces]
    for target in targets:
        if locate(root, target) is not None:
            raise TransformError(f"cannot split {params['from']}: {target} is already set")
    move_key(root, params["from"], targets[0])
    transform(root, {"key": targets[0]}, lambda _: parts[0])
    for previous, target, part in zip(targets, targets[1:], parts[1:], strict=False):
        set_after(root, previous, target, part)


def fill(root: Node, params: Mapping[str, Any]) -> None:
    """Give a key that is not set the value of another key, on the line below that key.

    Args:
        root: Document or table.
        params: ``key`` to fill, and ``from``, the key whose value it takes.

    Returns:
        None

    Raises:
        TypeError: If ``key`` lies inside a non-table.
    """
    found = locate(root, params["from"])
    if found is not None and locate(root, params["key"]) is None:
        set_after(root, params["from"], params["key"], plain(found[0][found[1]]))


def _as_list(value: Any, separator: str | None) -> list[Any]:
    """Wrap a scalar in a list, splitting strings on ``separator`` when given.

    Args:
        value: Current value.
        separator: Delimiter for strings such as ``"a,b"``; ``None`` wraps.

    Returns:
        list[Any]: The value as a list; lists pass through.

    Raises:
        None
    """
    if isinstance(value, list):
        return value
    if isinstance(value, str) and separator:
        return [part.strip() for part in value.split(separator) if part.strip()]
    return [value]
