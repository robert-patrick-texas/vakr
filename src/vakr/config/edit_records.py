"""Judge new content of the inventory, the collection rules, or the credentials (CONF-011).

Each of these files names things that another file holds: a device names a
credential, and the configuration says which addresses may be polled. So a
mistake can lie between two files. ``vakr.config.edit_check`` has the rule
for which one to refuse (E.14 decision 9), and this module keeps it for the
files that hold records.

Dependencies:
    vakr.config.upgrading: The line of a problem in a file of records.
    vakr.inventory, vakr.credentials: What these files may hold.

Safety:
    Read-only. A problem in the credentials file names its line and its key,
    never a value.

Example:
    >>> check_records(Path("x.toml"), b"a = ", lambda data: ([], [])).refused
    ('x.toml:1: invalid TOML: Invalid value',)
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vakr.config import project
from vakr.config.loader import EffectiveConfig
from vakr.config.records import MAX_FILE_BYTES, RecordsError, read_bounded, tables
from vakr.config.upgrading import located
from vakr.credentials.errors import CredentialFileError
from vakr.credentials.parse import parse_credentials
from vakr.credentials.protected import decode
from vakr.inventory import settings as inventory
from vakr.inventory.errors import InventoryError
from vakr.inventory.files import INVENTORY_FILE
from vakr.inventory.parse import parse_document
from vakr.inventory.source.settings import source_settings
from vakr.inventory.validate import Checks, validate_alone
from vakr.lifecycle.configmerge import Layer, LoadResult, read_document
from vakr.paths import InstallPaths
from vakr.policy.errors import PolicyIssue

type Findings = tuple[Sequence[PolicyIssue], Sequence[PolicyIssue]]
"""The problems that are certain, and those that a mistake in another file makes uncertain."""


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the check of new content found.

    Attributes:
        refused: Problems that keep the content from being saved.
        unsure: Problems that another file has a part in, while that file has
            a mistake of its own. They are named and block nothing.
    """

    refused: tuple[str, ...] = ()
    unsure: tuple[str, ...] = ()


def sound_config(result: LoadResult) -> EffectiveConfig:
    """Return the options with the default in place of each wrong value, so that rules can run.

    Args:
        result: The merged options, valid or not.

    Returns:
        EffectiveConfig: Options that each are valid by themselves.

    Raises:
        None
    """
    wrong = {issue.key.partition("[")[0] for issue in result.issues}
    defaults = {o.key: o.default for o in project.catalog().options if o.key in wrong}
    sound = LoadResult(result.values | defaults, result.sources)
    return EffectiveConfig(sound.nested(), sound.sources)


def check_records(
    path: Path, raw: bytes, check: Callable[[Mapping[str, Any]], Findings]
) -> Verdict:
    """Check the inventory or the collection rules.

    Args:
        path: The file.
        raw: Its new content.
        check: Finds the problems of the tables, by path inside the file.

    Returns:
        Verdict: Every problem, with its line where the file has one.

    Raises:
        None
    """
    if len(raw) > MAX_FILE_BYTES:
        return Verdict((f"{path}: larger than {MAX_FILE_BYTES} bytes (E.26)",))
    current = project.catalog().config_version
    document = read_document(Layer(path, raw), project.migrations(), current)
    if document.issues:
        return Verdict(tuple(str(issue) for issue in document.issues))
    certain, unsure = check(document.data)
    return Verdict(*(tuple(str(located(path, document.lines, issue)) for issue in issues)
                     for issues in (certain, unsure)))  # fmt: skip


def inventory_findings(data: Mapping[str, Any], paths: InstallPaths) -> Findings:
    """Check the inventory as the services do, but for what only another file gets wrong.

    Args:
        data: The file's tables.
        paths: Installation layout.

    Returns:
        Findings: The problems. Which addresses vakr may poll is uncertain
        while the configuration has a mistake.

    Raises:
        OSError: If an option file cannot be read.
    """
    try:
        inv = parse_document(data, INVENTORY_FILE)
    except InventoryError as exc:
        return exc.issues, ()
    names, _ = inventory.credential_names(paths.secrets_dir)
    if names is None:  # a mistake in the credentials file, or none yet: not this file's
        names = frozenset(d.credential for d in inv.devices if d.credential)
    options = project.inspect(paths.config_dir)
    anywhere = inventory.target_policy(EffectiveConfig({}))
    try:
        targets = inventory.target_policy(sound_config(options))
    except ValueError:  # the configuration's mistake
        targets = anywhere
    found = validate_alone(inv, Checks(names, None, targets)).problems
    if not options.issues:
        return found, ()
    certain = validate_alone(inv, Checks(names, None, anywhere)).problems
    return certain, [issue for issue in found if issue not in certain]


def check_credentials(path: Path, raw: bytes, paths: InstallPaths) -> Verdict:
    """Check the credentials file, and that no name goes that the other files use.

    Args:
        path: The file.
        raw: Its new content.
        paths: Installation layout.

    Returns:
        Verdict: The problems: lines and keys, never a value.

    Raises:
        OSError: If an option file cannot be read.
    """
    try:
        after = parse_credentials(decode(raw, path), path).credentials
    except CredentialFileError as exc:
        return Verdict(tuple(issue.render(path) for issue in exc.issues))
    before, _ = inventory.credential_names(paths.secrets_dir)
    lost = sorted((before or frozenset()) - set(after))
    users, complete = _credential_users(paths)
    gone = {name: f"{path}: credentials.{name}: taken out or renamed, but" for name in lost}
    used = tuple(f"{gone[name]} {users[name]} still names it" for name in lost if name in users)
    if used or complete:
        return Verdict(used)
    return Verdict((), tuple(f"{why} a file with a mistake may still name it"
                             for why in gone.values()))  # fmt: skip


def _credential_users(paths: InstallPaths) -> tuple[dict[str, str], bool]:
    """Find the credentials without which the services would not start.

    Args:
        paths: Installation layout.

    Returns:
        tuple[dict[str, str], bool]: The file or the option that has each
        name, and whether every place could be read. An inventory with a
        mistake still counts, as long as it is TOML.

    Raises:
        OSError: If an option file cannot be read.
    """
    result = project.inspect(paths.config_dir)
    config = sound_config(result)
    path = inventory.configured_path(config, paths.config_dir)
    complete = not result.issues
    try:
        devices = tables(read_bounded(path) or b"").get("devices")
    except RecordsError:
        devices, complete = None, False
    users: dict[str, str] = {}
    for device in devices if isinstance(devices, list) else ():
        if isinstance(device, dict) and isinstance(name := device.get("credential"), str):
            users[name] = str(path)
    source = source_settings(config)
    if source and source.default_credential:
        users.setdefault(source.default_credential, "inventory.source.default_credential")
    return users, complete
