"""``vakr config edit``: only content that the services take replaces a file (CFGM-T16, CONF-011).

The editor is a real program: a small script that puts prepared content into
the copy, as a person would, and leaves a backup of its own beside it.

Dependencies:
    pytest; vakr.cli.main; a POSIX shell.

Example:
    $ uv run pytest tests/unit/config/test_config_edit.py
"""

import io
import itertools
import os
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.unit.credentials.credentials_testkit import FakeSecrets, own_policy
from vakr.cli import config_edit
from vakr.cli.editor import EditStoppedError, editor_command, ended_by_signals
from vakr.cli.main import main
from vakr.config import start_check
from vakr.credentials.policy import FilePolicy
from vakr.lifecycle.update.units import Unit
from vakr.paths import InstallPaths
from vakr.service.units import UNITS

V = "config_version = 5\n"
DEVICE = f'{V}[[devices]]\nname = "r1"\naddress = "192.0.2.1"\n'
V2C = '[credentials.{}]\nversion = "2c"\ncommunity = "{}"\n'
FILES = {
    "config.toml": (f'{V}[update]\nchanel = "stable"\n', "config.toml:3: update.chanel: unknown"),
    "conf.d/50.toml": (f"{V}[scheduler]\nworkers = 0\n", "conf.d/50.toml:3: scheduler.workers"),
    "inventory.toml": (f'{DEVICE}[[devices]]\nname = "r1"\naddress = "192.0.2.2"\n',
                       "inventory.toml:6: devices[1].name: device name already used"),
    "policies.toml": (f"{V}[[interface_policy.rules]]\nname = 1\n",
                      "policies.toml:3: interface_policy.rules[0].name"),
    "credentials.toml": ("[credentials.core\n", "secrets/credentials.toml:1: TOML syntax error"),
}  # fmt: skip
"""For each file that a person may edit: a mistake, and how the refusal starts."""
GOOD = {
    "config.toml": f'{V}[update]\nchannel = "stable"\n',
    "conf.d/50.toml": f"{V}[scheduler]\nworkers = 20\n",
    "inventory.toml": DEVICE,
    "policies.toml": f"{V}# no rules yet\n",
    "credentials.toml": V2C.format("core", "not-a-real-one"),
}
OLD = {name: ("" if name == "credentials.toml" else V) + "# before\n" for name in FILES}
EDITOR = """#!/bin/sh
stat -c '%a %n' "$(dirname "$1")" >>"$WORK/folders"
cat "$1" >"$WORK/seen"
cp "$1" "$1~"
n=$(($(cat "$WORK/count" 2>/dev/null || echo 0) + 1))
echo $n >"$WORK/count"
[ -f "$WORK/$n.sh" ] && . "$WORK/$n.sh"
[ -f "$WORK/$n" ] && cp "$WORK/$n" "$1"
exit 0
"""


class Desk:
    """A relocated node and a person with an editor.

    Attributes:
        paths: The node.
        work: Folder of the editor's script, outside the node.
    """

    def __init__(self, paths: InstallPaths, work: Path, patch: pytest.MonkeyPatch) -> None:
        """Set the node and the editor up.

        Args:
            paths: The node.
            work: Folder for the script.
            patch: Sets the environment and the answers.

        Returns:
            None

        Raises:
            None
        """
        self.paths, self.work, self._patch = paths, work, patch
        self.run = paths.run_dir.parent
        self.run.mkdir()
        paths.secrets_dir.mkdir(mode=0o750)
        script = work / "editor.sh"
        script.write_text(EDITOR)
        script.chmod(0o755)
        for name in ("SUDO_EDITOR", "VISUAL"):
            patch.delenv(name, raising=False)
        patch.setenv("EDITOR", str(script))
        patch.setenv("WORK", str(work))

    def path(self, name: str) -> Path:
        """Find a file of the node.

        Args:
            name: As a person names it.

        Returns:
            Path: Where it is.

        Raises:
            None
        """
        folder = self.paths.secrets_dir if name == "credentials.toml" else self.paths.config_dir
        return folder / name

    def put(self, name: str, text: str) -> Path:
        """Write a file as a plain editor does.

        Args:
            name: As a person names it.
            text: Its content.

        Returns:
            Path: Where it is.

        Raises:
            None
        """
        path = self.path(name)
        path.write_text(text)
        path.chmod(0o640)
        return path

    def edit(self, name: str, *versions: str, answers: str = "", script: str = "") -> int:
        """Run the command with an editor that saves each version in turn.

        Args:
            name: The argument.
            versions: What the editor leaves, at each time that it opens.
            answers: What the person types at the question.
            script: Shell commands that the editor runs the first time.

        Returns:
            int: The exit status.

        Raises:
            None
        """
        for old in self.work.glob("[0-9cfs]*"):
            old.unlink()
        for number, text in enumerate(versions, 1):
            (self.work / str(number)).write_text(text)
        (self.work / "1.sh").write_text(script)
        self._patch.setattr(sys, "stdin", io.StringIO(answers))
        status = main(["config", "edit", name])
        assert list(self.run.iterdir()) == [], "a copy stayed behind"
        return status

    def backups(self) -> list[str]:
        """Read every backup.

        Args:
            None

        Returns:
            list[str]: Their contents.

        Raises:
            None
        """
        root = self.paths.state_dir / "config-backups"
        return [path.read_text() for path in root.rglob("*") if path.is_file()]


@pytest.fixture
def desk(
    root: InstallPaths, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Desk:
    """Give a person a node with an editor; the test user stands in for root.

    Args:
        root: Relocated installation.
        tmp_path_factory: Makes the editor's folder.
        monkeypatch: Sets the environment.

    Returns:
        Desk: The node and the editor.

    Raises:
        None
    """
    policy = own_policy()
    monkeypatch.setattr(FilePolicy, "for_host", classmethod(lambda _cls: policy))
    return Desk(root, tmp_path_factory.mktemp("editor"), monkeypatch)


@pytest.mark.parametrize("name", FILES)
def test_cfgm_t16_a_mistake_is_refused_and_its_correction_saved(
    desk: Desk, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """CFGM-T16: the refusal names the line; the second try keeps the mode and makes a backup.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        name: The file.

    Returns:
        None

    Raises:
        None
    """
    path = desk.put(name, OLD[name])
    path.chmod(0o600)
    bad, refusal = FILES[name]
    assert desk.edit(name, bad, GOOD[name], answers="y\n") == 0
    said = capsys.readouterr()
    assert said.err.startswith(f"{desk.paths.config_dir}/{refusal}")
    assert f"not saved: no service would start with this {path.name}: " in said.err
    assert f"saved {path}; " in said.out
    assert (path.read_text(), stat.S_IMODE(path.stat().st_mode)) == (GOOD[name], 0o600)
    assert (desk.work / "seen").read_text() == bad  # the second time, the person's own text
    modes = {line.split()[0] for line in (desk.work / "folders").read_text().splitlines()}
    assert modes == {"700"}
    secret = name == "credentials.toml"
    assert desk.backups() == ([] if secret else [OLD[name]])
    assert ("no backup was made" in said.out) == secret


@pytest.mark.parametrize("answer", ["n\n", "No\n", ""])
@pytest.mark.parametrize("name", FILES)
def test_cfgm_t16_giving_up_leaves_the_file_as_it_was(desk: Desk, name: str, answer: str) -> None:
    """CFGM-T16: there is no way to save a refused file; with nobody to answer, it ends.

    Args:
        desk: The node and the editor.
        name: The file.
        answer: What the person types; nothing is the end of the input.

    Returns:
        None

    Raises:
        None
    """
    path = desk.put(name, OLD[name])
    before = path.stat()
    assert desk.edit(name, FILES[name][0], answers=answer) == 78
    assert path.read_text() == OLD[name]
    assert path.stat().st_ino == before.st_ino
    assert desk.backups() == []


@pytest.mark.parametrize(("first", "second"), list(itertools.permutations(FILES, 2)))
def test_cfgm_t16_a_mistake_in_another_file_blocks_nothing(
    desk: Desk, capsys: pytest.CaptureFixture[str], first: str, second: str
) -> None:
    """CFGM-T16: with two bad files, each can be corrected; the other one is named.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        first: The bad file that is corrected first.
        second: The other one.

    Returns:
        None

    Raises:
        None
    """
    desk.path("conf.d").mkdir(exist_ok=True)
    paths = [desk.put(name, FILES[name][0]) for name in (first, second)]
    assert desk.edit(first, GOOD[first]) == 78
    said = capsys.readouterr()
    assert f"saved {paths[0]}; " in said.out
    assert "next: " not in said.out
    assert paths[1].name in said.err
    assert "would not start with the files as they are" in said.err
    assert desk.edit(second, GOOD[second]) == 0
    assert [path.read_text() for path in paths] == [GOOD[first], GOOD[second]]


@pytest.mark.parametrize(
    ("other", "name", "old", "new", "saved"),
    [
        # The role needs the address, which the drop-in gives.
        (("config.toml", f'{V}[node]\nrole = "peer"\nposition = "west"\n'), "conf.d/50.toml",
         f'{V}[node]\nprimary_url = "https://vakr.example.net"\n', f"{V}# none\n", False),
        # It was missing before, and this file has no part in it.
        (("config.toml", f'{V}[node]\nrole = "peer"\nposition = "west"\n'), "conf.d/50.toml",
         V, f"{V}# none\n", True),
        # The role is in the edited file, so its mistake is too.
        (("conf.d/50.toml", V), "config.toml", f'{V}[node]\nrole = "peer"\n',
         f'{V}# more\n[node]\nrole = "peer"\n', False),
        # A network that leaves out a device of the inventory.
        (("inventory.toml", DEVICE), "config.toml", V,
         f'{V}[security]\nallowed_target_cidrs = ["198.51.100.0/24"]\n', False),
        (("config.toml", f'{V}[security]\nallowed_target_cidrs = ["198.51.100.0/24"]\n'),
         "inventory.toml", V, DEVICE, False),
        # The inventory was wrong by itself already.
        (("inventory.toml", FILES["inventory.toml"][0]), "config.toml", V, GOOD["config.toml"],
         True),
        # A rule between two options of one file, left as it was.
        (("conf.d/50.toml", V), "config.toml", f'{V}[inventory.source]\nkind = "hirdir"\n',
         f'{V}# more\n[inventory.source]\nkind = "hirdir"\n', False),
        (("config.toml", f'{V}[inventory.source]\nkind = "hirdir"\n'), "conf.d/50.toml", V,
         GOOD["conf.d/50.toml"], True),
    ],
)  # fmt: skip
def test_cfgm_t16_a_mistake_between_two_files_blocks_where_the_edit_has_a_part_in_it(
    desk: Desk, other: tuple[str, str], name: str, old: str, new: str, saved: bool
) -> None:
    """CFGM-T16, E.14 decision 9: new by the edit, or gone without the file: then it blocks.

    Args:
        desk: The node and the editor.
        other: The file that stays, and its content.
        name: The edited file.
        old: What it held.
        new: What the person saves.
        saved: Whether vakr takes it.

    Returns:
        None

    Raises:
        None
    """
    desk.put(*other)
    path = desk.put(name, old)
    assert desk.edit(name, new) == 78
    assert path.read_text() == (new if saved else old)


def test_cfgm_t16_a_broken_config_that_names_a_broken_inventory_can_be_corrected(
    desk: Desk, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CFGM-T16: without config.toml the inventory would be another file, so its place is kept.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        tmp_path: Holds the inventory, outside ``/etc/vakr``.

    Returns:
        None

    Raises:
        None
    """
    inventory = tmp_path / "srv.toml"
    inventory.write_text(FILES["inventory.toml"][0])
    good = f'{V}[inventory]\nfile = "{inventory}"\n'
    path = desk.put("config.toml", f"{good}oops\n")
    assert desk.edit("config.toml", good) == 78
    assert path.read_text() == good
    assert desk.edit("inventory.toml", DEVICE) == 0
    assert inventory.read_text() == DEVICE
    capsys.readouterr()
    assert desk.edit(str(inventory)) == 0
    assert f"{inventory}: nothing changed" in capsys.readouterr().out
    assert desk.edit(str(desk.path("inventory.toml"))) == 2  # nobody reads that one


def test_cfgm_t16_a_credential_that_a_device_names_stays(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T16: the services refuse an inventory whose credential is gone, or a source's.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    both = V2C.format("core", "x") + V2C.format("spare", "y")
    path = desk.put("credentials.toml", both)
    desk.put("inventory.toml", f'{DEVICE}credential = "core"\n')
    assert desk.edit("credentials.toml", V2C.format("spare", "y")) == 78
    why = "credentials.core: taken out or renamed, but"
    assert f"{path}: {why} {desk.path('inventory.toml')} still names it" in capsys.readouterr().err
    assert desk.edit("credentials.toml", V2C.format("core", "z")) == 0
    path.write_text(both)
    bundle = 'kind = "hirdir"\nbundle = "/srv/x.json"\ndefault_credential = "spare"'
    desk.put("config.toml", f"{V}[inventory.source]\n{bundle}\n")
    assert desk.edit("credentials.toml", V2C.format("core", "z")) == 78
    assert "inventory.source.default_credential still names it" in capsys.readouterr().err
    # A name that was never there is the inventory's mistake, also beside a broken file.
    desk.put("config.toml", V)
    path.write_text("[broken\n")
    assert desk.edit("credentials.toml", V2C.format("other", "z")) == 78
    assert path.read_text() == V2C.format("other", "z")


def test_cfgm_t16_an_inventory_is_saved_before_the_credentials_exist(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T16: names that nobody can check don't block, but the person is told.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    text = f'{DEVICE}credential = "core"\n'
    assert desk.edit("inventory.toml", text) == 78
    assert desk.path("inventory.toml").read_text() == text
    assert "credential names not checked: no credentials file" in capsys.readouterr().err
    assert desk.edit("credentials.toml", V2C.format("core", "x")) == 0


def test_sec003_no_message_holds_a_secret(desk: Desk, capsys: pytest.CaptureFixture[str]) -> None:
    """SEC-003, CFGM-T16: a refusal, a save, and a failed save of the credentials show no value.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    fake, newer = FakeSecrets.generate(), FakeSecrets.generate()
    path = desk.put("credentials.toml", fake.file_text())
    good = newer.file_text()
    broken = good.replace(f'"{newer.community}"', f'"{newer.community}', 1)
    assert desk.edit("credentials.toml", broken, good, answers="\n") == 0
    theirs = f"printf '# theirs\\n' >>'{path}'\n"
    assert desk.edit("credentials.toml", fake.file_text(), script=theirs) == 1
    assert path.read_text() == f"{good}# theirs\n"
    said = capsys.readouterr()
    assert [x for x in (*fake.values(), *newer.values()) if x in said.out + said.err] == []
    assert desk.backups() == []


def test_cfgm_t16_what_somebody_else_saved_meanwhile_stays(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T16: the other save wins, and the person's own changes are printed, not lost.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    path = desk.put("config.toml", V)
    script = f"printf '# theirs\\n' >>'{path}'\n"
    assert desk.edit("config.toml", GOOD["config.toml"], script=script) == 1
    said = capsys.readouterr()
    assert path.read_text() == f"{V}# theirs\n"
    assert f"could not save {path}: changed meanwhile" in said.err
    assert '+channel = "stable"' in said.out
    fresh = desk.path("policies.toml")
    script = f"printf '# theirs\\n' >'{fresh}'\n"
    assert desk.edit("policies.toml", GOOD["policies.toml"], script=script) == 1
    assert fresh.read_text() == "# theirs\n"
    assert "+# no rules yet" in capsys.readouterr().out


def test_cfgm_t16_nothing_changed_means_nothing_saved(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T16: the status still says whether the services would start.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    path = desk.put("config.toml", V)
    before = path.stat()
    assert desk.edit("config.toml") == 0
    assert desk.edit("policies.toml") == 0  # a new file, closed as it opened
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert not desk.path("policies.toml").exists()
    assert "next: " not in capsys.readouterr().out
    path.write_text(FILES["config.toml"][0])
    assert desk.edit("config.toml") == 78
    said = capsys.readouterr()
    assert f"{path}: nothing changed" in said.out
    assert "update.chanel: unknown key" in said.err
    assert desk.backups() == []


@pytest.mark.parametrize("name", FILES)
def test_cfgm_t16_a_new_file_is_readable_by_the_services_alone(desk: Desk, name: str) -> None:
    """CFGM-T16: mode 0640 whatever the umask; a file of options or records starts with a version.

    Args:
        desk: The node and the editor.
        name: The file.

    Returns:
        None

    Raises:
        None
    """
    path = desk.path(name)
    path.unlink(missing_ok=True)
    if name.startswith("conf.d"):
        path.parent.rmdir()
    umask = os.umask(0o077)
    try:
        assert desk.edit(name, GOOD[name]) == 0
    finally:
        os.umask(umask)
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert (desk.work / "seen").read_text() == ("" if name == "credentials.toml" else V)
    if name.startswith("conf.d"):
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o755


def test_cfgm_t16_a_link_stays_a_link(desk: Desk, tmp_path: Path) -> None:
    """CFGM-T16: the file that the link names gets the new content.

    Args:
        desk: The node and the editor.
        tmp_path: Holds the file.

    Returns:
        None

    Raises:
        None
    """
    real = tmp_path / "inv.toml"
    real.write_text(V)
    desk.path("inventory.toml").symlink_to(real)
    assert desk.edit("inventory.toml", DEVICE) == 0
    assert desk.path("inventory.toml").readlink() == real
    assert real.read_text() == DEVICE
    missing = tmp_path / "rules.toml"
    desk.path("policies.toml").symlink_to(missing)
    assert desk.edit("policies.toml", GOOD["policies.toml"]) == 0
    assert desk.path("policies.toml").readlink() == missing
    assert missing.read_text() == GOOD["policies.toml"]


@pytest.mark.parametrize(
    ("name", "old", "new", "step"),
    [
        ("config.toml", V, f"{V}[scheduler]\nworkers = 20\n", "restart vakr.target"),
        ("config.toml", V, f"{V}[icmp]\nprobes = 4\n", "try-restart vakr-api"),
        ("config.toml", f'{V}[auth]\nsession_idle_timeout = "900h"\n', V, "restart vakr.target"),
        ("config.toml", V, f"{V}# a note\n", None),
        ("config.toml", "oops\n", f"{V}[icmp]\nprobes = 4\n", "restart vakr.target"),
        ("policies.toml", V, GOOD["policies.toml"], "reload vakr-collector"),
        ("inventory.toml", V, DEVICE, "vakr inventory plan"),
        ("credentials.toml", "", GOOD["credentials.toml"], "no restart is needed"),
    ],
)
def test_cfgm_t16_the_next_step_fits_what_changed(
    desk: Desk, capsys: pytest.CaptureFixture[str], name: str, old: str, new: str, step: str | None
) -> None:
    """CFGM-T16: the command restarts nothing, and says what the person has to do.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        name: The file.
        old: What it held.
        new: What the person saves.
        step: Part of the last line; ``None`` when there is nothing to do.

    Returns:
        None

    Raises:
        None
    """
    desk.put(name, old)
    assert desk.edit(name, new) == 0
    last = capsys.readouterr().out.splitlines()[-1]
    assert (step or "configuration valid") in last


@pytest.mark.parametrize(
    "name", ["nope.toml", "conf.d/x.txt", "conf.d/../x.toml", "conf.d/a/b.toml", "/etc/passwd", ""]
)
def test_conf011_only_vakrs_files_are_edited(
    desk: Desk, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    """CONF-011: the command runs as root, so it opens nothing that the services don't read.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        name: The argument.

    Returns:
        None

    Raises:
        None
    """
    assert desk.edit(name, "x") == 2
    assert "Name config.toml, conf.d/NAME.toml" in capsys.readouterr().err
    assert not (desk.work / "count").exists()


def test_conf011_the_command_says_when_it_needs_sudo(
    desk: Desk, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CONF-011: the person is told before they type anything.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        monkeypatch: Takes the right to write away, also from root.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(config_edit.os, "access", lambda *_args: False)
    assert desk.edit("config.toml", GOOD["config.toml"]) == 1
    assert "run it with sudo" in capsys.readouterr().err
    assert not (desk.work / "count").exists()


def test_cfgm_t16_an_editor_that_fails_saves_nothing(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T16: ``:cq`` in vim leaves with an error on purpose, to drop the changes.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    path = desk.put("config.toml", V)
    script = f"cp '{desk.work}/1' \"$1\"; exit 3\n"
    assert desk.edit("config.toml", GOOD["config.toml"], script=script) == 1
    assert "ended with status 3; nothing was saved" in capsys.readouterr().err
    assert path.read_text() == V


def test_conf011_the_editor_is_found_as_sudoedit_finds_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """CONF-011: three variables in order, then Ubuntu's ``editor``; a missing one is named.

    Args:
        monkeypatch: Finds every program but one.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr("shutil.which", lambda name: None if name == "gone" else f"/bin/{name}")
    environ = {"EDITOR": "c", "VISUAL": "b --wait 'x y'", "SUDO_EDITOR": "a"}
    assert editor_command(environ) == ["a"]
    del environ["SUDO_EDITOR"]
    assert editor_command(environ) == ["b", "--wait", "x y"]
    assert editor_command({"VISUAL": " ", "EDITOR": "c"}) == ["c"]
    assert editor_command({}) == ["editor"]
    with pytest.raises(EditStoppedError, match="no editor 'gone'"):
        editor_command({"EDITOR": "gone"})
    with pytest.raises(EditStoppedError, match="EDITOR is not a command"):
        editor_command({"EDITOR": "vi '"})


def _wait_for(ready: Callable[[], bool]) -> None:
    """Wait until something has happened, for at most 30 seconds.

    Args:
        ready: Says whether it has.

    Returns:
        None

    Raises:
        AssertionError: If it has not.
    """
    end = time.monotonic() + 30
    while not ready():
        assert time.monotonic() < end, "nothing happened"
        time.sleep(0.02)


@pytest.mark.parametrize(
    ("main", "dropin"),
    [
        # One rule words both mistakes in one line, so what is left reads like a new mistake.
        ('[spool]\ndirectory = "/run/spool"\n', "[spool]\nwarning_pct = 90\n"),
        # Where the inventory is decides what the other rules read.
        ("[inventory]\nfile = 5\n", "[scheduler]\nworkers = 0\n"),
        ('[inventory]\nfile = "a/b"\n', "oops\n"),
    ],
)
def test_cfgm_t16_two_bad_option_files_can_both_be_corrected(
    desk: Desk, main: str, dropin: str
) -> None:
    """CFGM-T16: in either order, and the own mistake of each still blocks it.

    Args:
        desk: The node and the editor.
        main: The mistake in ``config.toml``.
        dropin: The mistake in the drop-in.

    Returns:
        None

    Raises:
        None
    """
    bad = {"config.toml": f"{V}{main}", "conf.d/50.toml": f"{V}{dropin}"}
    for first, second in itertools.permutations(bad):
        for name, text in bad.items():
            desk.put(name, text)
        assert desk.edit(first, f"{bad[first]}# more\n") == 78
        assert desk.path(first).read_text() == bad[first]
        assert desk.edit(first, GOOD[first]) == 78
        assert desk.path(first).read_text() == GOOD[first]
        assert desk.edit(second, GOOD[second]) == 0


def test_cfgm_t16_a_keyword_that_moves_in_the_list_is_still_the_other_files_mistake(
    desk: Desk,
) -> None:
    """CFGM-T16: every file adds to one list, so a place in it says nothing about the file.

    Args:
        desk: The node and the editor.

    Returns:
        None

    Raises:
        None
    """
    table = f'{V}[[interface_classification.keywords]]\nkeyword = "{{}}"\ntag = "x"\n'
    desk.put("conf.d/50.toml", table.format("re:(a+)+$"))
    path = desk.put("config.toml", V)
    assert desk.edit("config.toml", table.format("LAB")) == 78
    assert path.read_text() == table.format("LAB")
    assert desk.edit("config.toml", table.format("re:(b+)+$")) == 78
    assert path.read_text() == table.format("LAB")  # a second one, of this file


PEER = '[node]\nrole = "peer"\nposition = "west"\n'


@pytest.mark.parametrize(
    ("other", "name", "old", "new", "doubt"),
    [
        # The mistake lies in the edited file, but the drop-in could have set a value too.
        (("conf.d/50.toml", FILES["conf.d/50.toml"][0]), "config.toml", V,
         f'{V}[auth]\nsession_idle_timeout = "20h"\nsession_lifetime = "2h"\n',
         "auth.session_idle_timeout (20h) must not exceed"),
        # The broken drop-in gives the address, so the role is no mistake at all.
        (("conf.d/50.toml", f'{V}[node]\nprimary_url = "https://vakr.example.net"\noops\n'),
         "config.toml", f"{V}{PEER}", f"{V}# more\n{PEER}", "node.primary_url: must be set"),
        (("config.toml", f'{V}typo = 1\n[security]\nallowed_target_cidrs = ["198.51.100.0/24"]\n'),
         "inventory.toml", V, DEVICE, "inventory.toml:4: devices[0].address: 192.0.2.1 is outside"),
        (("inventory.toml", "[broken\n"), "credentials.toml", V2C.format("core", "x"),
         V2C.format("spare", "x"), "credentials.core: taken out or renamed, but a file with a"),
    ],
)  # fmt: skip
def test_cfgm_t16_what_a_broken_file_makes_uncertain_is_said_and_blocks_nothing(
    desk: Desk, capsys: pytest.CaptureFixture[str], other: tuple[str, str], name: str, old: str,
    new: str, doubt: str,
) -> None:  # fmt: skip
    """CFGM-T16, E.14 decision 9: no mistake is saved in silence, and none blocks wrongly.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        other: The broken file, and its content.
        name: The edited file.
        old: What it held.
        new: What the person saves.
        doubt: What may be wrong with it.

    Returns:
        None

    Raises:
        None
    """
    broken = desk.put(*other)
    path = desk.put(name, old)
    assert desk.edit(name, new) == 78
    assert path.read_text() == new
    certain = "may be wrong too; certain once the mistake below is corrected: "
    doubts, _, rest = capsys.readouterr().err.partition(certain)
    assert doubt in doubts
    assert str(broken) in rest


def test_cfgm_t16_an_inventory_with_another_mistake_still_names_its_credentials(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T16: the name is there to read, whatever else is wrong in that file.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    path = desk.put("credentials.toml", V2C.format("core", "x"))
    desk.put("inventory.toml", f'{DEVICE}credential = "core"\ntypo = 1\n')
    assert desk.edit("credentials.toml", V2C.format("spare", "x")) == 78
    assert path.read_text() == V2C.format("core", "x")
    assert "inventory.toml still names it" in capsys.readouterr().err


@pytest.mark.parametrize("name", FILES)
@pytest.mark.parametrize(("state", "down"), [("failed", True), ("active", False)])
def test_cfgm_t16_a_service_that_is_down_needs_a_start(
    desk: Desk, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, name: str,
    state: str, down: bool,
) -> None:  # fmt: skip
    """CFGM-T16: the corrected file stopped the collector, and no reload starts it again.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        monkeypatch: Answers for systemd.
        name: The file that is corrected.
        state: State of the collector, which is enabled.
        down: Whether that is down.

    Returns:
        None

    Raises:
        None
    """
    units = {
        "vakr-collector.service": Unit(state, "enabled", "", ""),
        "vakr-api.service": Unit("inactive", "disabled", "", ""),  # nobody wants it
    }
    monkeypatch.setattr(config_edit, "ask_systemd", lambda _units: units)
    desk.put(name, FILES[name][0])
    assert desk.edit(name, GOOD[name]) == 0
    said = capsys.readouterr().out
    start = "next: run `sudo systemctl restart vakr.target`, because a service is down"
    assert (start in said) == down
    assert ("vakr inventory plan" in said) == (name == "inventory.toml")
    assert ("no restart is needed" in said) == (name == "credentials.toml" and not down)


@pytest.mark.parametrize("name", ["policies.toml", "credentials.toml"])
def test_cfgm_t16_a_mistake_counts_before_the_services_are_enabled(
    desk: Desk, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """CFGM-T16: the installation guide writes the files first and enables the collector last.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        monkeypatch: Answers for systemd.
        name: A file that only the collector reads.

    Returns:
        None

    Raises:
        None
    """
    units = dict.fromkeys(UNITS, Unit("inactive", "disabled", "", ""))
    monkeypatch.setattr("vakr.health.service_check.ask_systemd", lambda _units: units)
    path = desk.put(name, FILES[name][0])
    assert main(["config", "validate"]) == 0  # it asks only what an enabled service needs
    capsys.readouterr()
    assert desk.edit("inventory.toml", DEVICE) == 78
    assert path.name in capsys.readouterr().err


def test_sec003_the_changes_show_no_password_of_the_old_file(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """SEC-003, CFGM-T16: a proxy's address may hold one, though vakr refuses it.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    word = FakeSecrets.generate().auth
    proxy = f'{V}[network]\nhttps_proxy = "http://bob:{word}@proxy.example.net:3128"\n'
    path = desk.put("config.toml", proxy)
    script = f"printf '# theirs\\n' >>'{path}'\n"
    assert desk.edit("config.toml", GOOD["config.toml"], script=script) == 1
    said = capsys.readouterr()
    assert '-https_proxy = "http://***@proxy.example.net:3128"' in said.out
    assert word not in said.out + said.err


def test_cfgm_t16_a_missing_folder_is_named_before_the_person_types(
    desk: Desk, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T16: vakr makes ``conf.d`` alone; the package gives the secrets' folder its mode.

    Args:
        desk: The node and the editor.
        capsys: Output capture.

    Returns:
        None

    Raises:
        None
    """
    desk.paths.secrets_dir.rmdir()
    assert desk.edit("credentials.toml", GOOD["credentials.toml"]) == 1
    assert f"there is no folder {desk.paths.secrets_dir}" in capsys.readouterr().err
    assert not (desk.work / "count").exists()


def test_cfgm_t16_a_final_check_that_fails_is_not_silent(
    desk: Desk, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFGM-T16: the file is saved, but nobody knows whether the services would start.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        monkeypatch: Lets the child process fail.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(config_edit, "in_service_child", lambda _work: 1)
    assert desk.edit("config.toml", GOOD["config.toml"]) == 1
    said = capsys.readouterr()
    assert "saved " in said.out
    assert "next: " not in said.out
    assert "the check of all files did not finish" in said.err


def test_cfgm_t16_a_second_signal_does_not_stop_the_clean_up() -> None:
    """CFGM-T16: ``sudo`` and the terminal may both send one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """

    def hang_up() -> None:
        """Lose the connection, and get the second signal while cleaning up.

        Args:
            None

        Returns:
            None

        Raises:
            SystemExit: For the first signal.
        """
        with ended_by_signals():
            try:
                signal.raise_signal(signal.SIGHUP)
            finally:
                signal.raise_signal(signal.SIGTERM)

    before = signal.getsignal(signal.SIGTERM)
    with pytest.raises(SystemExit) as ended:
        hang_up()
    assert ended.value.code == 128 + signal.SIGHUP
    assert signal.getsignal(signal.SIGTERM) == before


def test_cfgm_t16_an_inventory_where_the_services_cannot_look_is_refused(
    desk: Desk, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFGM-T16, 15.3: ``ProtectHome=yes`` hides the folder that the new setting names.

    Args:
        desk: The node and the editor.
        capsys: Output capture.
        monkeypatch: Gives the collector's unit.

    Returns:
        None

    Raises:
        None
    """
    units = {"vakr-collector.service": Unit("", "", "", "", protect_home="yes")}
    monkeypatch.setattr(start_check, "services_to_check", lambda *_args, **_options: units)
    path = desk.put("config.toml", V)
    moved = f'{V}[inventory]\nfile = "{desk.paths.root}/home/ops/inv.toml"\n'
    assert desk.edit("config.toml", moved) == 78
    assert "keep it in" in capsys.readouterr().err
    assert path.read_text() == V


@pytest.mark.parametrize("first", [signal.SIGHUP, signal.SIGQUIT])
def test_cfgm_t16_a_lost_connection_leaves_no_copy(desk: Desk, first: signal.Signals) -> None:
    """CFGM-T16: a lost connection, or the key for SIGQUIT, and the SIGTERM that may follow.

    Args:
        desk: The node and the editor.
        first: The signal.

    Returns:
        None

    Raises:
        None
    """
    path = desk.put("credentials.toml", OLD["credentials.toml"])
    (desk.work / "1.sh").write_text(f"touch '{desk.work}/open'; exec sleep 60\n")
    command = [sys.executable, "-m", "vakr.cli.main", "config", "edit", "credentials.toml"]
    process = subprocess.Popen(command, env=dict(os.environ), stdin=subprocess.DEVNULL)  # noqa: S603
    try:
        _wait_for((desk.work / "open").exists)
        assert len(list(desk.run.iterdir())) == 1
        process.send_signal(first)
        process.send_signal(signal.SIGTERM)
        assert process.wait(30) in (128 + first, 128 + signal.SIGTERM)
    finally:
        process.kill()
        process.wait()
    assert list(desk.run.iterdir()) == []
    assert path.read_text() == OLD["credentials.toml"]
