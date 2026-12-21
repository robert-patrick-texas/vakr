"""Run the real snmpsim responder over simulator records (ADR-034).

snmpsim picks a data file by community: a request with community ``X`` is
answered from ``X.snmprec``. An SNMPv3 request picks it by context name
``X`` instead. The records are written under a temporary directory with
communities generated at test time, and the SNMPv3 users (made-up
passphrases) go in an arguments file there, so no community or passphrase
is ever committed or placed on a command line. The responder listens on
127.0.0.1 and is stopped when the context exits. It binds port 0, so the
kernel picks a free port as it binds, and the port is read from ``/proc``
(Linux): no other socket can take a port between a probe and the bind
(E.50 #19).

Dependencies:
    subprocess, socket, /proc: The responder process, its readiness probe, and its port.
    snmpsim: The ``snmpsim-command-responder`` entry point (dev dependency).
    tests.simulators.snmp.snmprec: ``write_snmprec``.

Example:
    $ uv run pytest tests/simulators/snmp/test_snmpsim_discovery.py
"""

import contextlib
import socket
import subprocess
import sys
import time
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from pyasn1.codec.ber import decoder, encoder
from pysnmp.proto import rfc1902
from pysnmp.proto.api import v2c as V2C  # noqa: N812

from tests.simulators.snmp.simtypes import DeviceSpec
from tests.simulators.snmp.snmprec import Record, write_snmprec

READY_TIMEOUT_S = 60.0
"""How long snmpsim may take to index its data files and answer."""
PROBE_TIMEOUT_S = 0.1
"""How long one readiness probe, or one wait for the responder to bind its port, lasts."""
SYS_UPTIME = (1, 3, 6, 1, 2, 1, 1, 3, 0)


@dataclass(frozen=True)
class V3User:
    """One SNMPv3 user for snmpsim, with made-up passphrases (SNMP-T02).

    Attributes:
        name: The USM user name.
        auth: snmpsim's authentication protocol and passphrase, or None.
        priv: snmpsim's privacy protocol and passphrase, or None.
    """

    name: str
    auth: tuple[str, str] | None = None
    priv: tuple[str, str] | None = None

    def args(self) -> list[str]:
        """Return snmpsim's options for this user.

        Args:
            None

        Returns:
            list[str]: ``--v3-user`` and its key and protocol options.

        Raises:
            None
        """
        lines = [f"--v3-user={self.name}"]
        for kind, pair in (("auth", self.auth), ("priv", self.priv)):
            if pair is not None:
                lines += [f"--v3-{kind}-proto={pair[0]}", f"--v3-{kind}-key={pair[1]}"]
        return lines


@dataclass(frozen=True)
class SnmpsimFleet:
    """Devices served by one running snmpsim.

    Attributes:
        port: The UDP port on 127.0.0.1.
        communities: Generated community by device name.
        specs: The devices.
    """

    port: int
    communities: dict[str, str]
    specs: tuple[DeviceSpec, ...]


def responder_path() -> Path:
    """Return the snmpsim responder installed next to this interpreter.

    Args:
        None

    Returns:
        Path: ``snmpsim-command-responder`` in the virtual environment.

    Raises:
        None
    """
    return Path(sys.executable).with_name("snmpsim-command-responder")


def _bound_port(pid: int) -> int | None:
    """Return the UDP port that a process has bound, once it has one.

    Linux lists each UDP socket with its inode in ``/proc/net/udp``, and each
    open socket of a process under ``/proc/<pid>/fd``.

    Args:
        pid: The responder's process ID.

    Returns:
        int | None: The port, or ``None`` before the responder has bound one.

    Raises:
        None
    """
    try:
        links = {str(fd.readlink()) for fd in Path(f"/proc/{pid}/fd").iterdir()}
        table = Path("/proc/net/udp").read_text(encoding="ascii").splitlines()[1:]
    except OSError:
        return None  # the process ended or closed a file meanwhile; the caller asks again
    for line in table:
        fields = line.split()
        if f"socket:[{fields[9]}]" in links:
            return int(fields[1].rpartition(":")[2], 16)
    return None


def _answers(port: int, community: str) -> bool:
    """Send one raw GET for ``sysUpTime.0`` and report whether it was answered.

    Args:
        port: The responder's port.
        community: A community with a data file.

    Returns:
        bool: True when a response arrived within ``PROBE_TIMEOUT_S``.

    Raises:
        None
    """
    message = V2C.Message()
    V2C.apiMessage.set_defaults(message)
    V2C.apiMessage.set_community(message, community)
    pdu = V2C.GetRequestPDU()
    V2C.apiPDU.set_defaults(pdu)
    V2C.apiPDU.set_varbinds(pdu, [(rfc1902.ObjectName(SYS_UPTIME), V2C.null)])
    V2C.apiMessage.set_pdu(message, pdu)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.settimeout(PROBE_TIMEOUT_S)
        probe.sendto(encoder.encode(message), ("127.0.0.1", port))
        try:
            data = probe.recv(65535)
        except TimeoutError:
            return False
    decoder.decode(data, asn1Spec=V2C.Message())
    return True


@contextmanager
def snmpsim(
    workdir: Path,
    devices: Mapping[str, Sequence[Record]],
    users: Sequence[V3User] = (),
    port: int = 0,
    engine_id: str = "auto",
) -> Generator[int]:
    """Serve each community's records with snmpsim until the context exits.

    Args:
        workdir: An empty temporary directory.
        devices: Records by community (or SNMPv3 context name).
        users: SNMPv3 users; none gives snmpsim's own default user.
        port: The UDP port; 0 lets the kernel choose.
        engine_id: The SNMPv3 engine ID in hex, or ``auto``.

    Returns:
        Generator[int]: Yields the UDP port on 127.0.0.1.

    Raises:
        RuntimeError: If the responder does not answer within 60 seconds.
    """
    data = workdir / "data"
    data.mkdir(exist_ok=True)
    for community, records in devices.items():
        write_snmprec(data / f"{community}.snmprec", records)
    options = [f"--v3-engine-id={engine_id}", f"--data-dir={data}"]
    options.append(f"--agent-udpv4-endpoint=127.0.0.1:{port}")
    args = workdir / "snmpsim.args"
    args.write_text("\n".join(options + [a for u in users for a in u.args()]), encoding="utf-8")
    argv = [
        str(responder_path()),
        f"--cache-dir={workdir / 'cache'}",
        "--log-level=error",
        f"--args-from-file={args}",
    ]
    with (workdir / "snmpsim.log").open("wb") as log:
        process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT)  # noqa: S603
    try:
        yield _wait_ready(process, next(iter(devices)))
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def _wait_ready(process: subprocess.Popen[bytes], community: str) -> int:
    """Wait until the responder has bound a port and answers on it, or fail.

    Args:
        process: The responder.
        community: A community it serves.

    Returns:
        int: The UDP port it answers on.

    Raises:
        RuntimeError: If it exits or stays silent for ``READY_TIMEOUT_S``.
    """
    deadline = time.monotonic() + READY_TIMEOUT_S
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("snmpsim exited during startup; see snmpsim.log")
        port = _bound_port(process.pid)
        if port is None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(PROBE_TIMEOUT_S)  # not bound yet; ends early if it exits
        elif _answers(port, community):
            return port
    raise RuntimeError("snmpsim did not answer within 60 s")
