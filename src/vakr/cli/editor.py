"""Run a person's own editor on a private copy of a file (CONF-011, E.14 decision 9).

``vakr config edit`` needs three things that have nothing to do with vakr's
files: which editor to start, how to start it so that Ctrl-C reaches the
editor alone, and how to end in order when the network connection of the
person is lost, so that a copy with secrets never stays behind.

Dependencies:
    subprocess, shlex: The editor, as a list of arguments.
    signal: Ctrl-C, a lost connection, and a stop.

Safety:
    No shell reads the editor's name or the file's. The signal handlers are
    put back when the work is done.

Example:
    >>> editor_command({"EDITOR": "sh -e"})
    ['sh', '-e']
"""

import contextlib
import shlex
import shutil
import signal
import subprocess
from collections.abc import Generator, Mapping
from pathlib import Path
from types import FrameType

EDITOR_VARIABLES = ("SUDO_EDITOR", "VISUAL", "EDITOR")
DEFAULT_EDITOR = "editor"
"""Ubuntu's link to the editor that the host's administrator chose."""


class EditStoppedError(Exception):
    """The edit ended without a save.

    Attributes:
        status: The command's exit status.
    """

    def __init__(self, status: int, message: str) -> None:
        """Record why.

        Args:
            status: The command's exit status.
            message: What to tell the person.

        Returns:
            None

        Raises:
            None
        """
        self.status = status
        super().__init__(message)


def editor_command(environ: Mapping[str, str]) -> list[str]:
    """Choose the editor, as ``sudoedit`` does.

    Args:
        environ: The environment. ``sudo`` usually takes these variables out.

    Returns:
        list[str]: The program and its arguments.

    Raises:
        EditStoppedError: If a variable can't be read, or the program is missing.
    """
    command = [DEFAULT_EDITOR]
    for name in EDITOR_VARIABLES:
        try:
            words = shlex.split(environ.get(name, ""))
        except ValueError as exc:
            raise EditStoppedError(1, f"{name} is not a command: {exc}") from None
        if words:
            command = words
            break
    if shutil.which(command[0]) is None:
        raise EditStoppedError(1, f"this host has no editor {command[0]!r}. Install one, or name "
                               "another: sudo env EDITOR=nano vakr config edit FILE")  # fmt: skip
    return command


def run_editor(command: list[str], copy: Path) -> None:
    """Run the editor on the copy and wait for it.

    Args:
        command: The editor.
        copy: The copy.

    Returns:
        None

    Raises:
        EditStoppedError: If it ends with an error, as ``:cq`` in vim does on purpose.
        OSError: If it cannot be started.
    """
    # Ctrl-C is for the editor. A handler, unlike SIG_IGN, is not handed on to it.
    old = signal.signal(signal.SIGINT, lambda _number, _frame: None)
    try:
        status = subprocess.run([*command, str(copy)], check=False).returncode  # noqa: S603
    finally:
        signal.signal(signal.SIGINT, old)
    if status != 0:
        raise EditStoppedError(1, f"{command[0]} ended with status {status}; nothing was saved")


def ask_again() -> bool:
    """Ask whether to edit the refused copy again.

    Args:
        None

    Returns:
        bool: ``True`` unless the person says no, or nobody is there to ask.

    Raises:
        None
    """
    try:
        return input("Edit it again? No drops your changes. [Y/n]: ").strip().lower() not in (
            "n", "no")  # fmt: skip
    except EOFError, KeyboardInterrupt:
        print()
        return False


@contextlib.contextmanager
def ended_by_signals() -> Generator[None]:
    r"""Let a lost connection end the command in order, so that no copy stays behind.

    Args:
        None

    Returns:
        Generator[None]: Nothing; the handlers are put back at the end.

    Raises:
        SystemExit: When SIGHUP, SIGTERM, or SIGQUIT (Ctrl-\) arrives.
    """
    numbers = (signal.SIGHUP, signal.SIGTERM, signal.SIGQUIT)

    def stop(number: int, _frame: FrameType | None) -> None:
        """End the command, and let no second signal stop the clean-up.

        Args:
            number: The signal.
            _frame: Where it arrived; unused.

        Returns:
            None

        Raises:
            SystemExit: Always.
        """
        for each in numbers:
            signal.signal(each, signal.SIG_IGN)
        raise SystemExit(128 + number)

    old = [(number, signal.signal(number, stop)) for number in numbers]
    try:
        yield
    finally:
        for number, handler in old:
            signal.signal(number, handler)
