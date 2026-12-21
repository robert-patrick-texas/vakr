"""The ``[inventory.source]`` settings: where the bundle is, and what a new device gets (E.43).

Without ``kind`` there is no source, and vakr works alone (META-017). A
setting that contradicts another is refused by ``vakr config validate``.
Whether a token is in the credentials file is for the pull and the report to say: a
missing token must not stop the collector, which never reads a bundle.

Dependencies:
    vakr.config.loader: The effective configuration.
    vakr.inventory.settings, vakr.config.targets: The credential names and the guardrails.

Safety:
    Holds the name of each token, never the token (SEC-001).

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
from vakr.config.targets import target_policy
from vakr.domain.targets import ALLOWED_KEY
from vakr.inventory.settings import credential_names
from vakr.inventory.source.bundle import PRODUCER
from vakr.inventory.source.terms import Terms
from vakr.inventory.upstream import ADDRESS_KEY
from vakr.paths import InstallPaths

PREFIX = "inventory.source"
HTTPS = "https://"
DEFAULT_STOP_PERCENT = 10


@dataclass(frozen=True, slots=True)
class SourceSettings:
    """Where vakr takes its inventory from.

    Attributes:
        bundle: An absolute path, or an ``https://`` address.
        audience: The short name that vakr has in hirdir.
        token: The name of the token in ``[secrets]``; empty for a file.
        default_credential: The SNMP credential of a new device, if one is set.
        auto: The timer applies a plan without a person (META-022).
        stop_percent: The share of hirdir's devices that may stop without a person.
        address: hirdir's own ``https://`` address, where the report goes.
        report_token: The name of the token for the report; empty for no report (META-023).
    """

    bundle: str
    audience: str = "vakr"
    token: str = ""
    default_credential: str | None = None
    auto: bool = False
    stop_percent: int = DEFAULT_STOP_PERCENT
    address: str = ""
    report_token: str = ""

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
            for name in ("bundle", "audience", "token", "default_credential",
                         "report_token")}  # fmt: skip
    return SourceSettings(text["bundle"], text["audience"] or "vakr", text["token"],
                          text["default_credential"] or None,
                          config.get(f"{PREFIX}.apply") == "auto",
                          int(config.get(f"{PREFIX}.auto_stop_percent") or DEFAULT_STOP_PERCENT),
                          str(config.get(ADDRESS_KEY) or ""), text["report_token"])  # fmt: skip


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
    if found.address and (why := _address_problem(found.address)):
        problems.append(f"{ADDRESS_KEY}: {why}")
    elif found.report_token and not found.address:
        problems.append(f"{ADDRESS_KEY}: say where the report goes, or take "
                        f"{PREFIX}.report_token out")  # fmt: skip
    if found.auto and not config.get(ALLOWED_KEY):
        problems.append(f'{PREFIX}.apply: "auto" sends SNMP credentials to each address that '
                        f"{PRODUCER} names, so list the networks that vakr may poll in "
                        f"{ALLOWED_KEY}")  # fmt: skip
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
    return _https_problem(bundle)


def _address_problem(address: str) -> str | None:
    """Check hirdir's own address, to which the path of a page is added (E.43 #23).

    Args:
        address: The setting.

    Returns:
        str | None: What is wrong, or ``None``.

    Raises:
        None
    """
    if why := _https_problem(address):
        return why
    return "must end before a ? or a #" if set("?#") & set(address) else None


def _https_problem(address: str) -> str | None:
    """Check an ``https://`` address.

    Args:
        address: The setting.

    Returns:
        str | None: What is wrong, or ``None``.

    Raises:
        None
    """
    try:
        parts = urlsplit(address)
        named = bool(parts.hostname) and parts.port != 0
    except ValueError:
        return "is not an address"
    checks = (
        (not address.isascii() or not address.isprintable() or " " in address,
         "has a character that an address can't have; write it as %XX"),
        (parts.scheme != "https" or not named, "must be an https:// address with a host"),
        (parts.username or parts.password,
         "must not hold a user or a password; name a token in inventory.source.token"),
    )  # fmt: skip
    return next((why for wrong, why in checks if wrong), None)
