"""E.49: ``vakr config validate`` and ``next_start`` ask whether ``vakr-api`` can serve (CONF-009).

Real sockets on loopback stand in for the API's port and for another
program: an address that is not this host's, a port another program
listens on, one the running ``vakr-api`` holds, a port below the host's
first unprivileged one, and the socket folder. No check leaves a socket or a
file behind. Through ``vakr config validate`` and the health check, the
answer is the same, and only while systemd says that ``vakr-api`` runs or is
enabled.

Dependencies:
    pytest, socket; vakr.config.api_serve; the config tests' relocated root.

Example:
    $ uv run pytest tests/unit/config/test_config_api_serve.py
"""

import os
import pwd
import socket
import stat
from collections.abc import Callable
from pathlib import Path

import pytest

from vakr.cli.main import main
from vakr.config import api_serve
from vakr.config.api_sandbox import sandbox_problem
from vakr.config.api_serve import socket_problems, tcp_problems
from vakr.config.start_check import RUNNING_ENV
from vakr.health import next_start, service_check
from vakr.health.model import Status
from vakr.lifecycle.update.process import RunResult
from vakr.lifecycle.update.units import read_units
from vakr.paths import InstallPaths
from vakr.service.units import API, COLLECTOR
from vakr.service.user import may_write


def test_e49_the_tcp_port_must_be_free_or_the_running_apis(
    monkeypatch: pytest.MonkeyPatch, loopback_port: int
) -> None:
    """E.49: not this host's address, another program's port, and a low port are problems.

    Args:
        monkeypatch: Makes this test's account the ``vakr`` user, and moves the first free port.
        loopback_port: A free port, held without a listener, as ``vakr-api`` may bind it.

    Returns:
        None

    Raises:
        None
    """
    (gone,) = tcp_problems("192.0.2.1", 8080, api_up=False, may_bind_low=False)
    assert gone.startswith("api.listen_address: 192.0.2.1 is no address of this host")
    with socket.create_server(("127.0.0.1", 0)) as held:
        port = held.getsockname()[1]
        assert tcp_problems("127.0.0.1", port, api_up=False, may_bind_low=False) == [
            f"api.port: another program listens on 127.0.0.1 port {port}"]  # fmt: skip
        assert tcp_problems("0.0.0.0", port, api_up=True, may_bind_low=False) != []  # noqa: S104
        monkeypatch.setattr(api_serve, "_service_uid", os.getuid)  # this account is vakr-api's
        assert tcp_problems("127.0.0.1", port, api_up=True, may_bind_low=False) == []
        assert tcp_problems("127.0.0.1", port, api_up=False, may_bind_low=False) != []
    free = loopback_port
    assert tcp_problems("127.0.0.1", free, api_up=False, may_bind_low=False) == []
    monkeypatch.setattr(api_serve, "_first_unprivileged", lambda: free + 1)
    (low,) = tcp_problems("127.0.0.1", free, api_up=False, may_bind_low=False)
    assert low == (f"api.port: vakr-api may not bind port {free}; below {free + 1} it needs "
                   "CAP_NET_BIND_SERVICE in its unit")  # fmt: skip
    assert tcp_problems("127.0.0.1", free, api_up=False, may_bind_low=True) == []
    with socket.create_server(("127.0.0.1", free)):  # the test binds left nothing behind
        pass


def test_e49_the_socket_folder_must_exist_and_take_the_socket(tmp_path: Path) -> None:
    """E.49: a missing folder that nothing makes, a file in the way, and a socket that answers.

    Args:
        tmp_path: Folders for the sockets.

    Returns:
        None

    Raises:
        None
    """
    run_dir = tmp_path / "run/vakr"
    assert socket_problems(run_dir / "api.sock", run_dir, api_up=False) == []  # tmpfiles makes it
    (missing,) = socket_problems(tmp_path / "x/api.sock", run_dir, api_up=False)
    assert missing.startswith(f"api.socket_path: {tmp_path / 'x'} does not exist")
    in_way = tmp_path / "api.sock"
    in_way.write_text("")
    assert socket_problems(in_way, run_dir, api_up=False) == [
        f"api.socket_path: {in_way} exists and is not a socket"]  # fmt: skip
    in_way.unlink()
    listening = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    with listening:
        listening.bind(str(in_way))
        listening.listen(1)
        assert socket_problems(in_way, run_dir, api_up=False) == [
            f"api.socket_path: another program answers on {in_way}"]  # fmt: skip
        assert socket_problems(in_way, run_dir, api_up=True) == []  # the running vakr-api's
    assert socket_problems(in_way, run_dir, api_up=False) == []  # stale: vakr-api removes it
    assert sorted(p.name for p in tmp_path.iterdir()) == ["api.sock"]


def test_e50_a_socket_folder_outside_read_write_paths_names_the_drop_in(tmp_path: Path) -> None:
    """E.50, CONF-009: ProtectSystem=strict keeps a folder outside ReadWritePaths read-only.

    Args:
        tmp_path: The socket's folder, which this account may write.

    Returns:
        None

    Raises:
        None
    """
    run_dir, sock = tmp_path / "run/vakr", tmp_path / "api.sock"
    packaged = ("strict", "/var/lib/vakr /run/vakr")
    (walled,) = socket_problems(sock, run_dir, api_up=False, sandbox=packaged)
    assert walled == (f"api.socket_path: vakr-api may not write {tmp_path}: its unit makes it "
                      f"read-only (ProtectSystem=strict); add a drop-in with "
                      f"ReadWritePaths={tmp_path}")  # fmt: skip
    dropped_in = ("strict", f"/var/lib/vakr /run/vakr -{tmp_path}")  # merged by systemd
    assert socket_problems(sock, run_dir, api_up=False, sandbox=dropped_in) == []
    assert socket_problems(sock, run_dir, api_up=False, sandbox=("no", "")) == []
    assert socket_problems(sock, run_dir, api_up=False) == []  # no answer: nothing is known
    assert sandbox_problem(Path("/etc/vakr"), "full", "") is not None
    assert sandbox_problem(Path("/srv/vakr"), "full", "") is None
    said = RunResult(0, "Id=vakr-api.service\nActiveState=active\nProtectSystem=strict\n"
                        "ReadWritePaths=/var/lib/vakr /run/vakr\n")  # fmt: skip
    unit = read_units(lambda *_a, **_k: said, "systemctl", (API,), 2)[API]
    assert (unit.protect_system, unit.writable) == packaged


def test_e50_6_read_write_paths_follow_symlinks_as_systemd_does(tmp_path: Path) -> None:
    """E.50 #6, CONF-009: a folder reached by a symlink or by ``..`` is judged where it is.

    Args:
        tmp_path: Holds the real folder, a symlink to it, and a folder beside it.

    Returns:
        None

    Raises:
        None
    """
    real, link = tmp_path / "run", tmp_path / "var-run"
    real.mkdir()
    link.symlink_to(real)  # as /var/run is /run on Ubuntu
    assert sandbox_problem(link / "vakr", "strict", f"/var/lib/vakr {real}") is None
    assert sandbox_problem(real / "vakr", "strict", f"/var/lib/vakr {link}") is None
    outside = real / ".." / "srv"
    assert sandbox_problem(outside, "strict", f"/var/lib/vakr {real}") is not None


def test_e49_the_socket_folder_is_judged_for_vakr_not_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """E.49: the owner and the mode decide, so root and a member of vakr's group agree.

    Args:
        tmp_path: The socket's folder.
        monkeypatch: Makes this test's account the service account.

    Returns:
        None

    Raises:
        None
    """
    me = pwd.getpwuid(os.getuid())
    other_uid, other_gid = me.pw_uid + 1, max([*os.getgrouplist(me.pw_name, me.pw_gid), 0]) + 1

    def folder(mode: int, uid: int, gid: int) -> os.stat_result:
        """Return a folder's stat with this mode and owner.

        Args:
            mode: The permission bits.
            uid: The owner.
            gid: The group.

        Returns:
            os.stat_result: The made-up stat.

        Raises:
            None
        """
        return os.stat_result((stat.S_IFDIR | mode, 0, 0, 1, uid, gid, 0, 0, 0, 0))

    assert may_write(folder(0o300, me.pw_uid, other_gid), me.pw_name)  # owner: u+wx
    assert not may_write(folder(0o577, me.pw_uid, me.pw_gid), me.pw_name)  # owner bits only
    assert may_write(folder(0o030, other_uid, me.pw_gid), me.pw_name)  # group: g+wx
    assert may_write(folder(0o003, other_uid, other_gid), me.pw_name)  # others: o+wx
    assert not may_write(folder(0o751, other_uid, other_gid), me.pw_name)  # /run/vakr, not ours
    assert may_write(folder(0o751, me.pw_uid, me.pw_gid), "no-such-account-here") is None
    monkeypatch.setattr(api_serve, "SERVICE_USER", me.pw_name)
    tmp_path.chmod(0o500)
    try:
        assert socket_problems(tmp_path / "api.sock", tmp_path, api_up=False) == [
            f"api.socket_path: {me.pw_name} can't make a socket in {tmp_path}"]  # fmt: skip
    finally:
        tmp_path.chmod(0o700)
    assert socket_problems(tmp_path / "api.sock", tmp_path, api_up=False) == []


def _systemd(monkeypatch: pytest.MonkeyPatch, root: InstallPaths, api: str) -> None:
    """Let systemd run on the relocated node, with the collector up and the API as given.

    Args:
        monkeypatch: Replaces the command runner.
        root: Relocated installation.
        api: The API's state and enablement, such as ``active enabled``.

    Returns:
        None

    Raises:
        None
    """
    units = {COLLECTOR: "active enabled", API: api}
    answer: Callable[..., RunResult] = lambda argv, **_: RunResult(0, "\n".join(  # noqa: E731
        f"Id={n}\nActiveState={units[n].split()[0]}\nUnitFileState={units[n].split()[1]}\n"
        for n in argv[3:]))  # fmt: skip
    monkeypatch.setattr(service_check, "run_command", answer)
    (root.run_dir.parent / "systemd/system").mkdir(parents=True)


@pytest.mark.parametrize(("api", "status"), [("active enabled", 78), ("inactive enabled", 78),
                                            ("inactive disabled", 0)])  # fmt: skip
def test_e49_validate_and_the_health_check_give_the_same_answer(
    root: InstallPaths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    api: str, status: int,
) -> None:  # fmt: skip
    """E.49 #25, #27, E.14 #10: an address not on this host stops an API that runs or is enabled.

    An update checks only an API that runs; for one that doesn't, the address stays a note.

    Args:
        root: Relocated installation.
        monkeypatch: Replaces the command runner.
        capsys: Output capture.
        api: The API's state and enablement.
        status: What ``vakr config validate`` exits with.

    Returns:
        None

    Raises:
        None
    """
    _systemd(monkeypatch, root, api)
    asked: list[tuple[str, ...]] = []
    answer = service_check.run_command
    monkeypatch.setattr(service_check, "run_command",
                        lambda argv, **k: asked.append(argv) or answer(argv, **k))  # fmt: skip
    (root.config_dir / "conf.d/50.toml").write_text('[api]\nlisten_address = "192.0.2.77"\n')
    assert main(["config", "validate"]) == status
    assert len(asked) == 1  # one question to systemd decides both the check and the notes
    said = capsys.readouterr()
    assert ("the API could not serve" in said.err) == (status == 78)
    assert "192.0.2.77 is no address of this host" in said.err or status == 0
    assert ("this host can't use 192.0.2.77 now" in said.out) == (status == 0)  # a note stays
    health = next_start.check_next_start()
    assert health.status is (Status.WARNING if status else Status.OK)
    assert "192.0.2.77" not in health.summary  # the kind and the count, never text from a file
    monkeypatch.setenv(RUNNING_ENV, "1")  # as the package's script and self-update run it
    update = 78 if api.startswith("active") else 0
    assert main(["config", "validate"]) == update
    assert ("this host can't use 192.0.2.77 now" in capsys.readouterr().out) == (update == 0)
