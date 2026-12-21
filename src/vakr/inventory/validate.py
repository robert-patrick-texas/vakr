"""Cross-record checks of ``inventory.toml`` against itself, storage, and policy (11.4, CONF-008).

Parsing proves each table is well formed; this module proves the file
makes sense as a whole:

- no two devices share a name or an address, no UUID is used twice, and no
  interface is annotated twice, in one form of its name or in two (META-024);
- every region and site is where the file says, has a name and a code of its
  own, and is named by a text that fits it alone (``placing``, E.41);
- every annotated device is declared in the file, and
  every credential name exists in the protected provider (names only; no
  secret is read here);
- every IP literal passes the target guardrails (15.5);
- no entry collides with an API-managed record by name, UUID, or address.
  File and API ownership never resolve by last writer (CONF-008): the
  operator removes the entry, or removes or retires the API record first;
- with an inventory source, no entry adds a record (META-020).

The services check the file when they start, and read no storage then. So
``validate_alone`` judges no region and no site: the services never act on the
file's places, and a text may name a stored one.

Problems fail validation; warnings (a device without a credential) are
printed and do not.

Dependencies:
    vakr.domain.targets, interface_names, placing, snapshot: Target policy,
        how names compare, places, and stored records.

Safety:
    Pure. Messages name credentials, never their secrets.

Example:
    >>> from vakr.inventory.snapshot import EMPTY
    >>> from vakr.inventory.model import InventoryFile
    >>> validate(InventoryFile("inventory.toml"), EMPTY, Checks()).problems
    ()
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from vakr.credentials.summary import CredentialSummary
from vakr.domain.enums import ReachabilityStrategy
from vakr.domain.regions import name_problem
from vakr.domain.targets import TargetPolicy, target_problem
from vakr.inventory.errors import Issue
from vakr.inventory.interface_names import interface_key
from vakr.inventory.model import FILE_OWNER, InventoryFile
from vakr.inventory.ownership import addition_problems, ownership_problems
from vakr.inventory.placing import Placed, place
from vakr.inventory.plan_interfaces import circuit_problems, type_problem
from vakr.inventory.snapshot import Snapshot
from vakr.inventory.upstream import Upstream


@dataclass(frozen=True, slots=True)
class Checks:
    """Facts from outside the file that validation needs.

    Attributes:
        credentials: SNMP credential names the provider defines; ``None``
            when the provider could not be read.
        credentials_problem: Why the provider could not be read.
        targets: The target guardrails (15.5).
        upstream: The inventory source, which then adds every new record (E.43 #16).
        summaries: The same credentials without their secrets, for the device form (E.51).
    """

    credentials: frozenset[str] | None = frozenset()
    credentials_problem: str | None = None
    targets: TargetPolicy = field(default_factory=TargetPolicy)
    upstream: Upstream | None = None
    summaries: tuple[CredentialSummary, ...] = ()


@dataclass(frozen=True, slots=True)
class Findings:
    """The outcome of validation.

    Attributes:
        problems: Errors; the file must not be applied while any exist.
        warnings: Advice that does not block applying.
    """

    problems: tuple[Issue, ...]
    warnings: tuple[Issue, ...] = ()


def _duplicates[T](
    items: Iterable[T], key: Callable[[T], object], at: Callable[[T], str], what: str,
    problems: list[Issue],
) -> None:  # fmt: skip
    """Report every entry whose key an earlier entry already used.

    Args:
        items: Entries in file order.
        key: The value that must be unique; ``None`` is skipped.
        at: The entry's path, including the field.
        what: What is duplicated, for the message.
        problems: Problems are appended here.

    Returns:
        None

    Raises:
        None
    """
    seen: dict[object, str] = {}
    for item in items:
        value = key(item)
        if value is None:
            continue
        if value in seen:
            problems.append(Issue(at(item), f"{what} already used by {seen[value]}"))
        else:
            seen[value] = at(item).rsplit(".", 1)[0]


def unique_problems(inv: InventoryFile, problems: list[Issue]) -> None:
    """Check names, UUIDs, addresses, and annotation targets are unique in the file.

    Args:
        inv: The file.
        problems: Problems are appended here.

    Returns:
        None

    Raises:
        None
    """
    _duplicates(inv.regions, lambda r: r.uuid, lambda r: f"{r.at}.uuid", "uuid", problems)
    _duplicates(inv.sites, lambda s: s.uuid, lambda s: f"{s.at}.uuid", "uuid", problems)
    _duplicates(inv.devices, lambda d: d.name, lambda d: f"{d.at}.name", "device name", problems)
    _duplicates(inv.devices, lambda d: d.uuid, lambda d: f"{d.at}.uuid", "uuid", problems)
    # An import row may omit the address (E.38); an empty one is not a duplicate.
    _duplicates(inv.devices, lambda d: d.address.lower() or None, lambda d: f"{d.at}.address",
                "address", problems)  # fmt: skip
    # One interface in two forms, such as Gi0/0/1 and GigabitEthernet0/0/1, is one (META-024).
    _duplicates(inv.annotations, lambda a: (a.device, interface_key(a.ifname)),
                lambda a: f"{a.at}.ifname", "this device and interface", problems)  # fmt: skip
    _duplicates(inv.annotations, lambda a: a.uuid, lambda a: f"{a.at}.uuid", "uuid", problems)


def _credentials(inv: InventoryFile, checks: Checks) -> tuple[list[Issue], list[Issue]]:
    """Check that the credentials devices name exist.

    Args:
        inv: The file.
        checks: Credential names.

    Returns:
        tuple[list[Issue], list[Issue]]: Problems and warnings.

    Raises:
        None
    """
    problems: list[Issue] = []
    warnings: list[Issue] = []
    names = checks.credentials
    for d in inv.devices:
        if d.credential is None and d.reachability is not ReachabilityStrategy.ICMP_ONLY:
            why = 'not set; SNMP polling will fail unless reachability = "icmp_only"'
            warnings.append(Issue(f"{d.at}.credential", why))
        elif d.credential is not None and names is not None and d.credential not in names:
            why = f"no SNMP credential named {d.credential!r} in the credentials file"
            problems.append(Issue(f"{d.at}.credential", why))
    if names is None and any(d.credential for d in inv.devices):
        why = f"credential names not checked: {checks.credentials_problem}"
        problems.append(Issue("devices", why))
    return problems, warnings


def _annotated(inv: InventoryFile) -> list[Issue]:
    """Check every annotated device is declared in the file.

    Args:
        inv: The file.

    Returns:
        list[Issue]: Problems.

    Raises:
        None
    """
    declared = {d.name for d in inv.devices}
    return [
        Issue(f"{a.at}.device", f"no [[devices]] entry named {a.device!r}")
        for a in inv.annotations
        if a.device not in declared
    ]


def file_problems(inv: InventoryFile) -> list[Issue]:
    """Run the cross-record checks that the file alone decides.

    Args:
        inv: The parsed file.

    Returns:
        list[Issue]: Problems.

    Raises:
        None
    """
    problems: list[Issue] = []
    unique_problems(inv, problems)
    return problems + _annotated(inv)


def name_warnings(inv: InventoryFile) -> list[Issue]:
    """List what only storage can judge in a file: names with ``>``, and unknown circuit types.

    ``vakr inventory apply`` takes either one only where it is stored already (E.41 #6, E.43 #27).

    Args:
        inv: The parsed file.

    Returns:
        list[Issue]: One warning for each, at its field.

    Raises:
        None
    """
    return [Issue(f"{e.at}.name", f"{why}; `vakr inventory apply` refuses it unless it is stored")
            for e in (*inv.regions, *inv.sites) if (why := name_problem(e.name))
            ] + [Issue(f"{a.at}.circuit_type", f"{why}; `vakr inventory apply` refuses another "
                       "type unless it is stored")
                 for a in inv.annotations if (why := type_problem(a, None))]  # fmt: skip


def validate_alone(inv: InventoryFile, checks: Checks) -> Findings:
    """Check a file without storage: its devices, credentials, and annotations (CONF-009).

    Args:
        inv: The parsed file.
        checks: Credential names and target guardrails.

    Returns:
        Findings: Problems and warnings; none of them is about a region or a site.

    Raises:
        None
    """
    problems: list[Issue] = []
    unique_problems(inv, problems)
    credential_problems, warnings = _credentials(inv, checks)
    problems += [*_targets(inv, checks), *credential_problems, *_annotated(inv)]
    return Findings(tuple(problems), tuple(warnings))


def _targets(inv: InventoryFile, checks: Checks) -> list[Issue]:
    """Check every address against the target guardrails (15.5).

    Args:
        inv: The file.
        checks: The guardrails.

    Returns:
        list[Issue]: Problems.

    Raises:
        None
    """
    return [Issue(f"{d.at}.address", f"{d.address} {why} (15.5)") for d in inv.devices
            if (why := target_problem(d.address, checks.targets)) is not None]  # fmt: skip


def validate(
    inv: InventoryFile, snapshot: Snapshot, checks: Checks, placed: Placed | None = None
) -> Findings:
    """Run every cross-record check.

    Args:
        inv: The parsed file.
        snapshot: Stored records (``EMPTY`` for a node with no database yet).
        checks: Credential names and target guardrails.
        placed: The file laid over the snapshot, when the caller has it.

    Returns:
        Findings: Problems and warnings, each in file order within its check.

    Raises:
        None
    """
    placed = placed or place(inv, snapshot, FILE_OWNER)
    problems: list[Issue] = []
    unique_problems(inv, problems)
    problems += _targets(inv, checks)
    ownership_problems(inv, snapshot, problems)
    problems += placed.problems + tuple(circuit_problems(inv, snapshot))
    addition_problems(inv, snapshot, placed.regions | placed.sites, checks.upstream, problems)
    credential_problems, warnings = _credentials(inv, checks)
    return Findings(tuple(problems + credential_problems + _annotated(inv)),
                    (*placed.warnings, *warnings))  # fmt: skip
