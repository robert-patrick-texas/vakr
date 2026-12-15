"""Every pair of mistakes in ``config.toml`` and a drop-in (CONF-011, CFGM-T16, E.14 decision 9).

Whose mistake it is decides whether ``vakr config edit`` saves a file. The
rules word their problems in many ways, and one mistake can hide another.
Single examples missed a case in which neither of two files could be
corrected, so this test tries each mistake beside each other one.

Dependencies:
    pytest; vakr.config.edit_check; the services' own check.

Example:
    $ uv run pytest tests/unit/config/test_edit_pairs.py
"""

import pytest

from vakr.config.edit_check import OperatorFile, check_content, find_file
from vakr.config.start_check import start_problem
from vakr.paths import InstallPaths

V = "config_version = 4\n"
KEYWORDS = "[[interface_classification.keywords]]\n"
MISTAKES = {
    "invalid TOML": "oops\n",
    "update.chanel": '[update]\nchanel = "x"\n',
    "scheduler.workers": "[scheduler]\nworkers = 0\n",
    "late_after": '[scheduler]\nlate_after = "50s"\nmax_start_delay = "5s"\n',
    "session_idle_timeout": '[auth]\nsession_idle_timeout = "20h"\nsession_lifetime = "2h"\n',
    "spool.directory must not": '[spool]\ndirectory = "/run/spool"\n',
    "spool.warning_pct": "[spool]\nwarning_pct = 90\n",
    "api.listen_address": '[api]\nlisten_address = "nope"\n',
    "api.trusted_proxies": '[api]\ntrusted_proxies = ["nope"]\n',
    "node.primary_url": '[node]\nrole = "peer"\nposition = "west"\n',
    "inventory.source.bundle": '[inventory.source]\nkind = "hirdir"\n',
    "keywords[": f'{KEYWORDS}keyword = "re:(a+)+$"\ntag = "x"\n',
    "devices[0].address": '[security]\nallowed_target_cidrs = ["198.51.100.0/24"]\n',
    "inventory.file: expected": "[inventory]\nfile = 5\n",
    "inventory.file: must match": '[inventory]\nfile = "a/b"\n',
}
"""A part of the message that names each mistake, and the mistake."""


@pytest.fixture
def pair(root: InstallPaths) -> list[OperatorFile]:
    """Make a node with a device, and find its two option files.

    Args:
        root: Relocated installation.

    Returns:
        list[OperatorFile]: ``config.toml`` and a drop-in.

    Raises:
        None
    """
    device = f'{V}[[devices]]\nname = "r1"\naddress = "192.0.2.1"\n'
    (root.config_dir / "inventory.toml").write_text(device)
    return [find_file(name, root) for name in ("config.toml", "conf.d/50.toml")]


def _is_hidden(mine: str, beside: str, dropin: bool) -> bool:
    """Say whether the other file's value takes the place of this one, so that nobody reads it.

    Args:
        mine: The mistake in the edited file.
        beside: The mistake in the other one.
        dropin: Whether the drop-in is the edited file, which wins.

    Returns:
        bool: ``True`` for two values of one option, in the file that loses.

    Raises:
        None
    """
    return not dropin and mine.startswith("inventory.file") and beside.startswith("inventory.file")


@pytest.mark.parametrize("dropin", [False, True])
@pytest.mark.parametrize("mine", MISTAKES)
def test_cfgm_t16_no_pair_of_mistakes_blocks_a_correction_or_is_saved_in_silence(
    root: InstallPaths, pair: list[OperatorFile], mine: str, dropin: bool
) -> None:
    """CFGM-T16: three edits beside each other mistake: correct mine, bring it in, keep it.

    Args:
        root: Relocated installation.
        pair: The two files.
        mine: The mistake in the edited file.
        dropin: Whether the drop-in is the edited file.

    Returns:
        None

    Raises:
        None
    """
    other, file = pair if dropin else reversed(pair)
    bad = V + MISTAKES[mine]
    other.path.write_text(V)
    file.path.write_text(V)
    assert check_content(file, bad.encode(), root).refused, "refused beside a good file"
    for beside, text in MISTAKES.items():
        other.path.write_text(V + text)
        file.path.write_text(bad)
        fixed = check_content(file, V.encode(), root)
        assert fixed.refused == (), f"the correction beside {beside}"
        for before in (V, bad):  # brought in now, or left as it was
            file.path.write_text(before)
            found = check_content(file, bad.encode(), root)
            file.path.write_text(bad)
            final = start_problem(every=True)
            assert final is not None
            said = " ".join([*found.refused, *found.unsure, *final[1]])
            assert mine in said or _is_hidden(mine, beside, dropin), f"silent beside {beside}"
