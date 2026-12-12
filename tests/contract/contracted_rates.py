"""What the upgrade makes of a contracted rate: one table for storage and for files (E.41 #17).

``contracted_bps`` becomes a download and an upload rate in Mb/s with two
decimals. Two migrations do that, one in SQL and one on ``inventory.toml``,
and they must round alike, or the next ``vakr inventory apply`` would see a
change nobody made.

Dependencies:
    None.

Example:
    >>> ROUNDED[1_544_000]
    1540000
"""

ROUNDED = {
    1: 10_000,  # too small to show: the smallest rate, never 0
    4_999: 10_000,
    10_000: 10_000,
    14_999: 10_000,
    15_000: 20_000,  # half up
    1_544_000: 1_540_000,  # a T1
    1_545_000: 1_550_000,
    100_000_000: 100_000_000,
    9_999_999_994_999: 9_999_999_990_000,
    9_999_999_995_000: 10**13,
    10**13: 10**13,
    10**13 + 4_999: 10**13,  # rounds down to the bound
}
"""Each contracted rate in bit/s, and the rate it becomes, for both directions."""

ABOVE_THE_BOUND = (10**13 + 5_000, 2**63 - 1)
"""Storage makes these 10 Tb/s; a file upgrade refuses them."""
