"""Judge the new content of one operator file before it is written (CONF-011, E.14 decision 9).

``vakr config edit`` asks here which file a name means, and what keeps its
new content from being saved. The running services read ``/etc/vakr`` once,
at their start, so a mistake that a person saves later stops them at the
next reboot. The check is theirs, made on content that no file holds yet.

Only a mistake that belongs to the edited file blocks it. With mistakes in
two files, neither could be corrected otherwise. A value is wrong by itself,
so its file is known. A rule between options reads several files, and
``_own`` says when the edited one has a part in the problem.

Dependencies:
    vakr.config.start_check, project: The rules, and the option files.
    vakr.config.edit_records: The inventory, the rules, and the credentials.

Safety:
    Read-only. Messages name files, lines, and keys, never a secret.

Example:
    >>> find_file("policies.toml", InstallPaths.under(Path("/"))).path
    PosixPath('/etc/vakr/policies.toml')
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path
from typing import Any

from vakr.config import project
from vakr.config.edit_records import (
    Verdict,
    check_credentials,
    check_records,
    inventory_findings,
    sound_config,
)
from vakr.config.start_check import rule_problems
from vakr.credentials.provider import CREDENTIALS_FILE
from vakr.inventory.files import INVENTORY_FILE
from vakr.inventory.settings import FILE_KEY, configured_path
from vakr.lifecycle.configmerge import Issue, Layer, LoadResult, load_config, read_layers
from vakr.paths import InstallPaths
from vakr.policy.files import POLICIES_FILE
from vakr.policy.files import content_problems as policy_problems

VALUES = "values"
"""The group of the problems that one file decides alone."""
POSITION = re.compile(r"\[\d+\]")
"""A place in a list that several files add to, so another file's edit moves it."""


class Kind(Enum):
    """What an operator file holds, which decides its check and its next step."""

    OPTIONS = auto()
    INVENTORY = auto()
    POLICIES = auto()
    CREDENTIALS = auto()


@dataclass(frozen=True, slots=True)
class OperatorFile:
    """A file that a person may edit.

    Attributes:
        path: Where it is, whether it exists or not.
        kind: What it holds.
    """

    path: Path
    kind: Kind


def find_file(name: str, paths: InstallPaths) -> OperatorFile:
    """Find the operator file that a person names.

    Args:
        name: A name inside ``/etc/vakr``, or a whole path. The inventory
            answers to ``inventory.toml`` wherever ``inventory.file`` puts it.
        paths: Installation layout.

    Returns:
        OperatorFile: The file.

    Raises:
        ValueError: If vakr reads no such file.
        OSError: If an option file cannot be read.
    """
    layout = project.layout(paths.config_dir)
    stock = configured_path(sound_config(project.inspect(paths.config_dir)), paths.config_dir)
    credentials = paths.secrets_dir / CREDENTIALS_FILE
    known = {
        layout.main_path: Kind.OPTIONS,
        paths.config_dir / POLICIES_FILE: Kind.POLICIES,
        credentials: Kind.CREDENTIALS,
        stock: Kind.INVENTORY,
    }
    short = {INVENTORY_FILE: stock, CREDENTIALS_FILE: credentials}
    path = short.get(name, paths.config_dir / name)
    if path in known:
        return OperatorFile(path, known[path])
    if path.parent == layout.config_dir / layout.dropin_dir and path.suffix == ".toml":
        return OperatorFile(path, Kind.OPTIONS)
    raise ValueError(f"the services read no file {name!r}. Name config.toml, conf.d/NAME.toml, "
                     f"{INVENTORY_FILE}, {POLICIES_FILE}, or {CREDENTIALS_FILE}")  # fmt: skip


def check_content(file: OperatorFile, raw: bytes, paths: InstallPaths) -> Verdict:
    """Say what keeps new content from being saved.

    Args:
        file: The file.
        raw: Its new content, which is not written yet.
        paths: Installation layout.

    Returns:
        Verdict: One line for each problem; it may be saved when none is refused.

    Raises:
        OSError: If another operator file cannot be read.
    """
    if file.kind is Kind.OPTIONS:
        return _check_options(file.path, raw, paths)
    if file.kind is Kind.CREDENTIALS:
        return check_credentials(file.path, raw, paths)
    if file.kind is Kind.POLICIES:
        return check_records(file.path, raw, lambda data: (policy_problems(data), ()))
    return check_records(file.path, raw, lambda data: inventory_findings(data, paths))


def _check_options(path: Path, raw: bytes, paths: InstallPaths) -> Verdict:
    """Check ``config.toml`` or a drop-in, laid over the other option files.

    Args:
        path: The file.
        raw: Its new content.
        paths: Installation layout.

    Returns:
        Verdict: The problems that belong to this file. Those of a rule are
        uncertain while any option has a wrong value, because the rule then
        judges a default in its place.

    Raises:
        OSError: If another option file cannot be read.
    """
    layout = project.layout(paths.config_dir)
    now = read_layers(layout)
    others = [layer for layer in now if layer.path != path]
    candidate = sorted([*others, Layer(path, raw)],
                       key=lambda layer: (layer.path != layout.main_path, layer.path))  # fmt: skip
    old, new = _load(now), _load(candidate)
    judged = not any(issue.origin.path == str(path) for issue in old.issues)
    before, after = _problems(old) if judged else None, _problems(new)
    # Without this file, the inventory must still be the one that it names. Otherwise a
    # mistake in that inventory would look like one of this file.
    named_here = new.sources[FILE_KEY][-1].path == str(path)
    place = {FILE_KEY: new.values[FILE_KEY]} if named_here else None
    without = _problems(_load(others, place))
    own = {group: _own(lines, before[group] if before else None, without[group])
           for group, lines in after.items()}  # fmt: skip
    values = tuple(own.pop(VALUES))
    rules = tuple(line for lines in own.values() for line in lines)
    return Verdict(values, rules) if after[VALUES] else Verdict(rules)


def _load(layers: Sequence[Layer], overrides: Mapping[str, Any] | None = None) -> LoadResult:
    """Merge and check option files.

    Args:
        layers: The files, lowest precedence first.
        overrides: Values that win over every file.

    Returns:
        LoadResult: The values and the problems.

    Raises:
        None
    """
    return load_config(project.catalog(), project.migrations(), layers, overrides)


def _problems(result: LoadResult) -> dict[str, list[str]]:
    """Find every problem of the merged options, by the rule that found it.

    Args:
        result: The merged options.

    Returns:
        dict[str, list[str]]: The wrong values under ``VALUES``, the values
        that another option asks for, and the problems of each rule.

    Raises:
        None
    """
    asked = [issue for issue in result.issues if _is_asked_for(issue, result)]
    return {
        VALUES: [str(issue) for issue in result.issues if issue not in asked],
        "asked for": [str(issue) for issue in asked],
        **rule_problems(sound_config(result)),
    }


def _is_asked_for(issue: Issue, result: LoadResult) -> bool:
    """Say whether a value is missing only because another option needs it.

    Args:
        issue: A problem of the merged options.
        result: The options.

    Returns:
        bool: ``True`` for a problem between options, such as a peer without
        ``node.primary_url``, which two files may share.

    Raises:
        None
    """
    option = project.catalog().option(issue.key)
    return bool(option and option.required_when and result.values[issue.key] in ("", []))


def _own(found: list[str], before: list[str] | None, without: list[str]) -> list[str]:
    """Keep the problems of one rule that belong to the edited file.

    They are another file's when they stay without the edited one. But where
    the rule passed before, the edit broke it, whoever else has a part in it.

    Args:
        found: The problems with the new content.
        before: Those with the file as it is; ``None`` when that file had a
            wrong value, so nobody can say what the rule judged.
        without: Those without the file.

    Returns:
        list[str]: The problems to refuse for.

    Raises:
        None
    """
    if before == []:
        return found
    ours, theirs = (Counter(POSITION.sub("[]", line) for line in lines)
                    for lines in (found, without))  # fmt: skip
    surplus = ours - theirs
    return [line for line in found if surplus[POSITION.sub("[]", line)]]
