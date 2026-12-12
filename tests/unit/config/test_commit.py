"""Writing several operator files as one change, when something goes wrong (CFGM-003, CFGM-T14).

Dependencies:
    pytest: Temporary directories and failing file systems.

Example:
    $ uv run pytest tests/unit/config/test_commit.py
"""

import errno
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from vakr.cli.main import main
from vakr.config import upgrading
from vakr.lifecycle.configmerge import NotRestoredError, fileio, rewriting
from vakr.lifecycle.configmerge.fileio import atomic_write, commit, read_regular
from vakr.paths import InstallPaths

type Change = tuple[Path, bytes, bytes]


@pytest.fixture
def changes(tmp_path: Path) -> list[Change]:
    """Write three files that a change is about to replace.

    Args:
        tmp_path: Temporary directory.

    Returns:
        list[Change]: Each path, its content, and the new content.

    Raises:
        None
    """
    found = []
    for name in ("a", "b", "c"):
        path = tmp_path / name / f"{name}.toml"
        path.parent.mkdir()
        path.write_bytes(b"old")
        found.append((path, b"old", b"new"))
    return found


def _refuse(match: Callable[[Path], bool]) -> Callable[[Path], None]:
    """Make a directory sync that some file systems refuse.

    Args:
        match: Picks the directories that refuse.

    Returns:
        Callable[[Path], None]: A stand-in for ``fileio._fsync_directory``.

    Raises:
        None
    """

    def sync(directory: Path) -> None:
        """Refuse to sync a chosen directory.

        Args:
            directory: The directory.

        Returns:
            None

        Raises:
            OSError: For a chosen directory.
        """
        if match(directory):
            raise OSError(errno.EINVAL, "Invalid argument")

    return sync


def test_cfgm_t14_a_failure_after_the_rename_is_undone_too(
    changes: list[Change], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFGM-T14: a refused directory sync leaves every file as it was, the replaced one included.

    Args:
        changes: The files.
        tmp_path: Temporary directory.
        monkeypatch: Makes the sync fail.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(fileio, "_fsync_directory", _refuse(lambda d: d.name == "b"))
    with pytest.raises(OSError, match="Invalid argument") as caught:
        commit(tmp_path, changes, tmp_path / "bk")
    assert not isinstance(caught.value, NotRestoredError)
    assert [path.read_bytes() for path, _, _ in changes] == [b"old"] * 3


def test_cfgm_t14_every_restore_is_tried_and_the_lost_file_is_named(
    changes: list[Change], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFGM-T14: one file that cannot be put back does not keep the others from it.

    Args:
        changes: The files.
        tmp_path: Temporary directory.
        monkeypatch: Makes writes fail.

    Returns:
        None

    Raises:
        None
    """
    real = fileio.atomic_write

    def full(path: Path, data: bytes, like: Path | None = None, **options: bytes | None) -> None:
        """Run out of space at the third file, and when restoring the second.

        Args:
            path: Destination.
            data: Content.
            like: Mode template.
            **options: What the file must still hold.

        Returns:
            None

        Raises:
            OSError: As above.
        """
        if like is None and (path.name, data) in (("c.toml", b"new"), ("b.toml", b"old")):
            raise OSError(errno.ENOSPC, "No space left on device")
        real(path, data, like, **options)

    monkeypatch.setattr(fileio, "atomic_write", full)
    with pytest.raises(NotRestoredError) as caught:
        commit(tmp_path, changes, tmp_path / "bk")
    (a, _, _), (b, _, _), (c, _, _) = changes
    assert (a.read_bytes(), b.read_bytes(), c.read_bytes()) == (b"old", b"new", b"old")
    (backup,) = (tmp_path / "bk").iterdir()
    assert "No space left on device" in str(caught.value)
    assert f"not put back: {b}; the old content is in {backup}" in str(caught.value)


def test_cfgm_t14_an_edit_made_meanwhile_is_kept(
    changes: list[Change], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CFGM-T14: a file that someone saves during the upgrade stops it, and keeps the edit.

    Args:
        changes: The files.
        tmp_path: Temporary directory.
        monkeypatch: Saves the second file after the backup.

    Returns:
        None

    Raises:
        None
    """
    real, edited = fileio.write_backup, changes[1][0]

    def slow(*args: object, **options: object) -> Path:
        """Write the backup, while a person saves a file.

        Args:
            *args: As for ``write_backup``.
            **options: As for ``write_backup``.

        Returns:
            Path: The backup.

        Raises:
            None
        """
        backup = real(*args, **options)  # ty: ignore[invalid-argument-type]
        edited.write_bytes(b"edited")
        return backup

    monkeypatch.setattr(fileio, "write_backup", slow)
    with pytest.raises(OSError, match="changed meanwhile; run the command again"):
        commit(tmp_path, changes, tmp_path / "bk")
    assert [path.read_bytes() for path, _, _ in changes] == [b"old", b"edited", b"old"]


def test_cfgm_t14_the_upgrade_says_which_files_it_changed(
    root: InstallPaths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T14: "unchanged" is said only when it is true.

    Args:
        root: Relocated installation.
        monkeypatch: Makes the commit fail.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    (root.config_dir / "conf.d/10-a.toml").write_text("config_version = 2\n")
    for error, said in (
        (OSError("disk full"), "failed, operator files unchanged: disk full"),
        (NotRestoredError("x; not put back: a"), "failed, some files changed: x; not put back: a"),
    ):

        def failing(*_args: object, failure: OSError = error, **_options: object) -> Path:
            """Fail as the file system would.

            Args:
                *_args: Ignored.
                failure: What to raise.
                **_options: Ignored.

            Returns:
                Path: Never.

            Raises:
                OSError: Always.
            """
            raise failure

        monkeypatch.setattr(upgrading, "upgrade", failing)
        assert main(["config", "upgrade"]) == 1
        assert f"config upgrade {said}" in capsys.readouterr().err


def test_only_a_regular_file_is_read(root: InstallPaths, tmp_path: Path) -> None:
    """E.26: a named pipe in a file's place is refused at once, for every reader.

    Args:
        root: Relocated installation.
        tmp_path: Temporary directory.

    Returns:
        None

    Raises:
        None
    """
    pipe = root.config_dir / "inventory.toml"
    os.mkfifo(pipe)
    for path in (pipe, tmp_path, Path("/dev/zero")):
        with pytest.raises(OSError, match="not a regular file"):
            read_regular(path, 10)
    assert read_regular(tmp_path / "missing", 10) is None
    assert main(["inventory", "validate"]) == 1
    assert main(["config", "upgrade"]) == 78


def test_a_file_full_of_unknown_keys_is_refused_before_the_slow_parser(
    root: InstallPaths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CFGM-T13: ``tomlkit`` took a minute on 100 KB of dotted keys; it must not see them.

    Args:
        root: Relocated installation.
        monkeypatch: Fails the test when ``tomlkit`` parses the file.
        capsys: Captures output.

    Returns:
        None

    Raises:
        None
    """
    keys = "".join(f"match.k{i} = 1\n" for i in range(8_000))
    text = f'[[interface_policy.rules]]\nname = "a"\n{keys}match.provider = ["x"]\n'
    (root.config_dir / "policies.toml").write_text(text)
    monkeypatch.setattr(rewriting.tomlkit, "parse", lambda _text: pytest.fail("slow parser used"))
    assert main(["policy", "validate", str(root.config_dir / "policies.toml")]) == 1
    assert main(["config", "upgrade"]) == 78
    assert "match.k7999: unknown key" in capsys.readouterr().err


def test_a_write_keeps_the_mode_and_the_content_it_replaces(tmp_path: Path) -> None:
    """CFGM-T14: ``replacing`` refuses a file that holds something else, and leaves no scrap.

    Args:
        tmp_path: Temporary directory.

    Returns:
        None

    Raises:
        None
    """
    path = tmp_path / "a.toml"
    path.write_bytes(b"one")
    with pytest.raises(OSError, match="changed meanwhile"):
        atomic_write(path, b"three", replacing=b"two")
    assert [p.name for p in tmp_path.iterdir()] == ["a.toml"]
    atomic_write(path, b"two", replacing=b"one")
    assert path.read_bytes() == b"two"
