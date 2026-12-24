"""The form of an interface sample that a partner on an older release reads (E.57 #12, MPOS-004).

The two nodes are updated one by one. The release before E.57 refuses an
envelope with a key that it does not know, and one refused envelope stops
its whole pull. So a node sends the dropped packets only to a partner that
asks for them; any other partner gets the envelope without those keys, with
a checksum of its own, and goes on copying. A reader takes a missing key
as ``null`` (``Field.added``), so the drops of that copy are "not measured".

Dependencies:
    hashlib: SHA-256, as in ``vakr.domain.envelope``.
    vakr.domain.codec_fields: The keys.

Safety:
    Pure. The checksum covers exactly what is sent.

Example:
    >>> sorted(DISCARD_KEYS)[0]
    'in_discard_delta'
"""

import hashlib
from typing import Any

from vakr.domain.codec_fields import DISCARD_KEYS
from vakr.domain.envelope import CHECKSUM_PREFIX
from vakr.domain.json_values import canonical_json


def without_drops(wire: dict[str, Any]) -> dict[str, Any]:
    """Return an envelope without the keys of dropped packets, sealed again.

    Args:
        wire: An envelope's wire dict (``envelope_to_dict``).

    Returns:
        dict[str, Any]: The same dict when it has none of the keys, else a new one.

    Raises:
        ValidationError: If the dict is not JSON-compatible.
    """
    if not DISCARD_KEYS & wire["payload"].keys():
        return wire
    unsigned = {k: v for k, v in wire.items() if k != "checksum"}
    unsigned["payload"] = {k: v for k, v in wire["payload"].items() if k not in DISCARD_KEYS}
    digest = hashlib.sha256(canonical_json(unsigned)).hexdigest()
    return {**unsigned, "checksum": f"{CHECKSUM_PREFIX}{digest}"}
