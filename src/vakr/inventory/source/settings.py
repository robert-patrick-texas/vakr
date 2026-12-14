"""The ``[inventory.source]`` settings: where the bundle is, and what a new device gets (E.43).

Without ``kind`` there is no source, and vakr works alone (META-017). A
setting that contradicts another is refused by ``vakr config validate``.
Whether the token is in the credentials file is for the pull to say: a
missing token must not stop the collector, which never reads a bundle.

Dependencies:
    vakr.config.loader: The effective configuration.
    vakr.inventory.settings: The credential names and the guardrails.

Safety:
    Holds the name of a token, never the token (SEC-001).

Example:
    >>> from vakr.config.loader import EffectiveConfig
    >>> source_settings(EffectiveConfig({})) is None
    True
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from vakr.config.loader import EffectiveConfig
from vakr.inventory.settings import credential_names, target_policy
from vakr.inventory.source.bundle import PRODUCER
from vakr.inventory.source.terms import Terms
from vakr.paths import InstallPaths

PREFIX = "inventory.source"
HTTPS = "https://"


@dataclass(frozen=True, slots=True)
class SourceSettings:
    """Where vakr takes its inventory from.

    Attributes:
        bundle: An absolute path, or an ``https://`` address.
        audience: The short name that vakr has in hirdir.
        token: The name of the token in ``[secrets]``; empty for a file.
        default_credential: The SNMP credential of a new device, if one is set.
    """

    bundle: str
    audience: str = "vakr"
    token: str = ""
    default_credential: str | None = None

    @property
    def over_https(self) -> bool:
        """Whether the bundle is fetched, and not read from a file.

        Args:
            None

        Returns:
            bool: ``True`` for an ``https://`` address.

        Raises:
            None
        """
        return self.bundle.lower().startswith(HTTPS)


def source_settings(config: EffectiveConfig) -> SourceSettings | None:
    """Read the settings.

    Args:
        config: The effective configuration.

    Returns:
        SourceSettings | None: ``None`` without a source.

    Raises:
        None
    """
    if not config.get(f"{PREFIX}.kind"):
        return None
    text = {name: str(config.get(f"{PREFIX}.{name}") or "")
            for name in ("bundle", "audience", "token", "default_credential")}  # fmt: skip
    return SourceSettings(text["bundle"], text["audience"] or "vakr", text["token"],
                          text["default_credential"] or None)  # fmt: skip


def source_terms(
    config: EffectiveConfig, settings: SourceSettings, fresh: Iterable[str] = ()
) -> Terms:
    """Return what a plan needs beside the bundle and the store.

    Args:
        config: The effective configuration.
        settings: The source's settings.
        fresh: The keys of the records that a person called new.

    Returns:
        Terms: The audience, the credential of a new device, the guardrails, and those keys.

    Raises:
        ValueError: If a guardrail entry is not an address or a network.
    """
    return Terms(settings.audience, settings.default_credential, target_policy(config),
                 frozenset(fresh))  # fmt: skip


def source_problems(config: EffectiveConfig) -> list[str]:
    """``vakr config validate`` rule: the settings of the source agree with one another.

    Args:
        config: The effective configuration.

    Returns:
        list[str]: One line for each problem, starting with the key.

    Raises:
        None
    """
    found = source_settings(config)
    if found is None:
        return []
    problems = []
    if why := _bundle_problem(found.bundle):
        problems.append(f"{PREFIX}.bundle: {why}")
    elif found.over_https and not found.token:
        problems.append(f"{PREFIX}.token: name the token for {PRODUCER}; it goes in [secrets] of "
                        "credentials.toml")  # fmt: skip
    if found.default_credential is not None:
        names, _ = credential_names(InstallPaths.from_environment().secrets_dir)
        if names is not None and found.default_credential not in names:
            problems.append(f"{PREFIX}.default_credential: no SNMP credential named "
                            f"{found.default_credential!r} in the credentials file")  # fmt: skip
    return problems


def _bundle_problem(bundle: str) -> str | None:
    """Check where the bundle is said to be.

    Args:
        bundle: The setting.

    Returns:
        str | None: What is wrong, or ``None``.

    Raises:
        None
    """
    if not bundle:
        return "say where the bundle is: an absolute path, or an https:// address"
    if "://" not in bundle:
        return None if PurePosixPath(bundle).is_absolute() else "must be an absolute path"
    try:
        parts = urlsplit(bundle)
        named = bool(parts.hostname) and parts.port != 0
    except ValueError:
        return "is not an address"
    checks = (
        (not bundle.isascii() or not bundle.isprintable() or " " in bundle,
         "has a character that an address can't have; write it as %XX"),
        (parts.scheme != "https" or not named, "must be an https:// address with a host"),
        (parts.username or parts.password,
         "must not hold a user or a password; name a token in inventory.source.token"),
    )  # fmt: skip
    return next((why for wrong, why in checks if wrong), None)
