"""A field-kit walk of a stack becomes simulator data of the same shape (FIELD-002, FIELD-005).

The stack of three of ``hardware_dataset`` is written the way
``snmpbulkwalk -On -Ot -Oe`` prints it, into the field kit's two files,
pseudonymized by the kit's walk scrub, and converted by walk2rec. What comes
out has every OID and tag of the dataset: only the serial numbers and the
MAC addresses differ (blueprint E.46 #56 and #57). So a real stack's capture
becomes a fixture that vakr's tests read the way they read the dataset.

Dependencies:
    walk2rec: The portable converter (on the test path).
    fieldkit_mibscrub, fieldkit_scrub, fieldkit_pseudo: The field kit's walk scrub.
    tests.simulators.snmp.hardware_dataset: The stack of three.

Example:
    $ uv run pytest tests/simulators/snmp/test_stack_capture.py
"""

from pathlib import Path

import walk2rec
from fieldkit_mibscrub import scrub_walk
from fieldkit_pseudo import Pseudonymizer
from fieldkit_scrub import Scrubber

from tests.simulators.snmp.hardware_dataset import CSW_SWITCH, ENT, STACK_SERIALS, hardware_records
from tests.simulators.snmp.snmprec import Record

_TYPES = {"2": "INTEGER", "6": "OID", "66": "Gauge32"}
SERIAL = ".".join(map(str, (*ENT, 11))) + "."
MAC = ".".join(map(str, (*CSW_SWITCH, 7))) + "."


def walk_line(record: Record) -> str:
    """Write one record as net-snmp prints it with no MIB loaded.

    Args:
        record: A record of the dataset.

    Returns:
        str: Such as ``.1.3.6.1.2.1.47.1.1.1.1.5.1 = INTEGER: 11``.

    Raises:
        KeyError: For a tag that the hardware dataset doesn't use.
    """
    oid = "." + ".".join(map(str, record.oid))
    if record.tag == "4x":
        octets = (record.value[i : i + 2].upper() for i in range(0, len(record.value), 2))
        return f"{oid} = Hex-STRING: {' '.join(octets)}"
    if record.tag == "4":
        return f'{oid} = STRING: "{record.value}"'
    dot = "." if record.tag == "6" else ""  # net-snmp -On prints an OID with its first dot
    return f"{oid} = {_TYPES[record.tag]}: {dot}{record.value}"


def test_field005_a_scrubbed_stack_walk_converts_to_the_same_fixture(tmp_path: Path) -> None:
    """Scrub, then convert: the same OIDs and tags, with other serials and MACs (E.46 #57).

    Args:
        tmp_path: The walk files.

    Returns:
        None

    Raises:
        None
    """
    records = hardware_records("stack3")
    scrubber = Scrubber(Pseudonymizer(bytes(32)))
    files = []
    for name, prefix in (("entPhysicalTable", ENT), ("cswStackInfo", CSW_SWITCH[:-2])):
        text = "".join(walk_line(r) + "\n" for r in records if r.oid[: len(prefix)] == prefix)
        files.append(tmp_path / f"{name}.txt")
        files[-1].write_text(scrub_walk(scrubber, text))
    found, problems = walk2rec.convert_files(files, walk2rec.DEFAULT_HEX_HINTS)
    assert problems == []
    original = {".".join(map(str, r.oid)): r for r in records}
    assert found.keys() == original.keys()
    for oid, record in original.items():
        tag, value = found[oid]
        if oid.startswith(SERIAL) and record.value:
            assert (tag, value) == ("4", scrubber.text(record.value)), oid
        elif oid.startswith(MAC) and record.value.strip("0"):
            assert (tag, len(value)) == ("4x", 12), oid
            assert value != record.value, oid
        else:
            assert (tag, value) == (record.tag, record.value), oid
    # Each member keeps a serial number of its own, and none is the real one.
    serials = {found[f"{SERIAL}{number * 1000}"][1] for number in STACK_SERIALS}
    assert len(serials) == 3
    assert not serials & set(STACK_SERIALS.values())
