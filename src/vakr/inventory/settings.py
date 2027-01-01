"""Inventory settings from configuration, and the ``vakr config validate`` rule (CONF-009).

``inventory.file`` locates the file (empty: ``inventory.toml`` in the
configuration directory, 11.1). ``security.allowed_target_cidrs`` and
``security.denied_target_addresses`` are the target guardrails (15.5), read by
``vakr.config.targets.target_policy``.
Credential *names* come from the protected provider; a provider that
cannot be read is reported, never guessed around.

``inventory_problems`` is the cross-option rule ``vakr config validate``
runs: when the inventory file exists, it must parse and pass every check
that does not need the metadata database. ``vakr inventory validate`` also
checks the file against storage (CONF-008). The rule looks for the file in
the configuration directory that is checked (the installed one, relocated by
``VAKR_ROOT``, or ``--config-dir``), or at ``inventory.file`` when that is set.

Dependencies:
    vakr.credentials: The provider, for names only.
    vakr.config.targets: The target guardrails.
    vakr.inventory.files, validate: Reading and checks.

Safety:
    Reads credential names, never secret values; messages from the
    provider never contain secrets.

Example:
    >>> from vakr.config.loader import EffectiveConfig
    >>> configured_path(EffectiveConfig({}), Path("/etc/vakr")).name
    'inventory.toml'
"""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from vakr.config.loader import EffectiveConfig
from vakr.config.targets import target_policy
from vakr.credentials.errors import CredentialError
from vakr.credentials.provider import FileCredentialProvider
from vakr.credentials.summary import CredentialSummary
from vakr.inventory.errors import InventoryError, Issue, render_issues
from vakr.inventory.files import (
    INVENTORY_FILE,
    filed_devices,
    inventory_path,
    read_inventory,
    read_raw,
)
from vakr.inventory.model import DeviceEntry
from vakr.inventory.parse import parse_document
from vakr.inventory.upstream import upstream_of
from vakr.inventory.validate import Checks, file_problems, name_warnings, validate_alone
from vakr.lifecycle.configmerge.lines import key_lines
from vakr.paths import InstallPaths

FILE_KEY = "inventory.file"


def credential_names(
    secrets_dir: Path | None, *, development: bool = False
) -> tuple[frozenset[str] | None, str | None]:
    """Return the SNMP credential names the provider defines.

    Args:
        secrets_dir: Directory of ``credentials.toml``; ``None`` for the installed one.
        development: Tolerate unsafe permissions (developer workstations only).

    Returns:
        tuple[frozenset[str] | None, str | None]: The names, or ``None``
        and why the provider could not be read.

    Raises:
        None
    """
    found, why = credential_summaries(secrets_dir, development=development)
    return (None if found is None else frozenset(s.name for s in found)), why


def credential_summaries(
    secrets_dir: Path | None, *, development: bool = False
) -> tuple[tuple[CredentialSummary, ...] | None, str | None]:
    """Describe the SNMP credentials without their secrets (E.51).

    Args:
        secrets_dir: Directory of ``credentials.toml``; ``None`` for the installed one.
        development: Tolerate unsafe permissions (developer workstations only).

    Returns:
        tuple[tuple[CredentialSummary, ...] | None, str | None]: The
        credentials, or ``None`` and why the provider could not be read.

    Raises:
        None
    """
    try:
        found = FileCredentialProvider(secrets_dir, development=development).summaries()
    except CredentialError as exc:
        return None, str(exc)
    return tuple(s for s in found if s.kind == "snmp"), None


def checks_for(config: EffectiveConfig, secrets_dir: Path | None, *, development: bool) -> Checks:
    """Build validation checks from configuration and the credential provider.

    Args:
        config: The effective configuration.
        secrets_dir: Directory of ``credentials.toml``.
        development: Tolerate unsafe credential-file permissions.

    Returns:
        Checks: Credential names, guardrails, and the inventory source.

    Raises:
        ValueError: If a guardrail entry is invalid.
    """
    found, why = credential_summaries(secrets_dir, development=development)
    names = None if found is None else frozenset(s.name for s in found)
    return Checks(names, why, target_policy(config), upstream_of(config), found or ())


def configured_path(config: EffectiveConfig, config_dir: Path) -> Path:
    """Return where the inventory file is.

    Args:
        config: The effective configuration.
        config_dir: The configuration directory.

    Returns:
        Path: ``inventory.file``, or ``inventory.toml`` in ``config_dir``.

    Raises:
        None
    """
    return inventory_path(config_dir, config.get(FILE_KEY) or "")


def devices_in_file(config: EffectiveConfig, config_dir: Path) -> tuple[DeviceEntry, ...] | None:
    """Return the devices of the inventory file as it is now; see ``filed_devices``.

    Args:
        config: The effective configuration.
        config_dir: The configuration directory.

    Returns:
        tuple[DeviceEntry, ...] | None: The devices; ``None`` while the file can't be used.

    Raises:
        None
    """
    return filed_devices(configured_path(config, config_dir))


def content_problems(data: Mapping[str, Any]) -> Sequence[Issue]:
    """Check an inventory file's content, as ``vakr config upgrade`` does before it writes.

    Only what the file alone decides: whether a credential or a stored site
    exists says nothing about a migration, and must not stop an update.

    Args:
        data: The file's tables, from ``vakr.config.records.tables``.

    Returns:
        Sequence[Issue]: Every problem, with paths relative to the file.

    Raises:
        None
    """
    try:
        return file_problems(parse_document(data, INVENTORY_FILE))
    except InventoryError as exc:
        return exc.issues


def inventory_warnings(config: EffectiveConfig, config_dir: Path) -> list[str]:
    """Return the advice of ``vakr config validate`` and ``upgrade`` on the inventory file.

    Args:
        config: The effective configuration.
        config_dir: The configuration directory.

    Returns:
        list[str]: One ``file: path: reason`` line for each old name with ``>``;
        empty when the file is missing or can't be read, which is a problem, not advice.

    Raises:
        None
    """
    try:
        inv = read_inventory(configured_path(config, config_dir))
    except InventoryError:
        return []
    return render_issues(inv.source, name_warnings(inv)) if inv else []


def places_note(config: EffectiveConfig, config_dir: Path) -> list[str]:
    """Say that ``vakr config validate`` judged no region and no site of the file (E.41).

    Args:
        config: The effective configuration.
        config_dir: The configuration directory.

    Returns:
        list[str]: One line when the file declares or names a region or a site, else nothing.

    Raises:
        None
    """
    try:
        inv = read_inventory(configured_path(config, config_dir))
    except InventoryError:
        return []
    if inv is None or not (inv.regions or inv.sites or any(d.site for d in inv.devices)):
        return []
    return ["note: regions and sites are checked by `vakr inventory validate`, which reads the "
            "database"]  # fmt: skip


def inventory_problems(config: EffectiveConfig, config_dir: Path | None = None) -> list[str]:
    """``vakr config validate`` rule: the inventory file, if any, is valid (E.26 #5).

    Args:
        config: The effective configuration.
        config_dir: The configuration directory that ``config`` came from;
            ``None`` for the installed one. Credential names are the installed node's.

    Returns:
        list[str]: One ``file: path: reason`` line per problem, with the file's whole path.

    Raises:
        None
    """
    paths = InstallPaths.from_environment()
    path = configured_path(config, config_dir or paths.config_dir)
    try:
        inv = read_inventory(path)
        if inv is None:
            return []
        checks = checks_for(config, paths.secrets_dir, development=False)
    except InventoryError as exc:
        return render_issues(str(path), exc.issues, _key_lines(path))
    except ValueError as exc:
        return [str(exc)]
    found = validate_alone(inv, checks).problems
    return render_issues(str(path), found, _key_lines(path)) if found else []


def _key_lines(path: Path) -> dict[str, int]:
    """Find the line of each key in the inventory, so that a problem names its line (E.50).

    Args:
        path: The inventory file.

    Returns:
        dict[str, int]: The lines; empty when the file can't be read.

    Raises:
        None
    """
    try:
        raw = read_raw(path)
    except InventoryError:
        return {}
    return key_lines(raw.decode("utf-8", "replace")) if raw else {}
