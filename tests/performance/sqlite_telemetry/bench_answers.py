r"""Time every list, ranking and page, and compare the answers with an earlier run (by hand).

A change for speed must give the same answers. ``--save`` keeps the times and the whole
answers of a run in a file, and ``--against`` compares a run with such a file: it names each
answer that differs, and each kind of place where it does, once. ``--only`` takes the answers whose
label has a text, such as "traffic". Two runs compare only over the same directory, or over a
copy of it. ``--unused 40`` leaves 40% of the ports of a directory without new samples, once.
Appendix E.64 and later have the times.

A new minute is timed with every ``Kept`` store of the services empty, as the clock of a
benchmark stands still. An answer that is kept in any other way must be forgotten in
``forget`` too, or its time here says nothing.

Dependencies:
    tests.performance.sqlite_telemetry.bench_network, bench_pages, bench_views, rough_ports.

Example:
    $ uv run python -m tests.performance.sqlite_telemetry.bench_answers DIR \
        --devices 2600 --ports 30 --runs 3 --save before.json
    $ uv run python -m tests.performance.sqlite_telemetry.bench_answers DIR --against before.json
"""

import json
import os
import re
import resource
import statistics
import sys
import time
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple
from uuid import UUID

from tests.contract.contract_dashboards import dashboard
from tests.performance.sqlite_telemetry.bench_network import Network, arguments
from tests.performance.sqlite_telemetry.bench_pages import pages
from tests.performance.sqlite_telemetry.bench_views import views
from tests.performance.sqlite_telemetry.rough_ports import leave_unused, roughen
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.ids import DashboardId, DeviceId
from vakr.logic.link_state import LinkWord
from vakr.query import InterfaceListRequest, InterfaceScope, to_jsonable
from vakr.query.history_limits import RankingWindow
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.kept import Kept
from vakr.query.ranking_views import RankingRequest

_PAGE = DashboardId(UUID("01900000-0000-7000-8000-000000000001"))
"""One ID for every page, so that two runs give the same answer."""
_ROUGH = "rough"
"""A file that says that the network has its uneven ports."""
_UNUSED = "unused"
"""A file that says how many of each hundred ports of the network are unused."""
_PLACES = 5
"""Kinds of differences of one answer that are printed."""


class Answer(NamedTuple):
    """One answer to work out.

    Attributes:
        work: Works it out.
        timed: Time it several times; else it is only compared.
        fresh: Forget what is kept before each time, as at a new minute.
    """

    work: Callable[[], Any]
    timed: bool = True
    fresh: bool = False


def forget(network: Network) -> None:
    """Empty every ``Kept`` store of the services, as a new minute does.

    Args:
        network: The filled stores.

    Returns:
        None

    Raises:
        None
    """
    overview = network.overview
    for service in (network.pages, overview, *vars(overview).values()):
        for held in vars(service).values() if hasattr(service, "__dict__") else ():
            if isinstance(held, Kept):
                held.clear()


def lists(network: Network) -> dict[str, Answer]:
    """Return the interface lists: each order timed, and more pages, scopes and states compared.

    Args:
        network: The filled stores.

    Returns:
        dict[str, Answer]: By label.

    Raises:
        None
    """
    catalog = network.overview.catalog
    index = catalog.inventory()
    ask, site = InterfaceListRequest, next(iter(index.sites))
    last = catalog.interface_list(ask(limit=1)).total - 50
    wan = InterfaceScope(wan_only=True)

    def listed(timed: bool = False, limit: int = 50, **choice: Any) -> Answer:
        """Return one page of a list.

        Args:
            timed: Whether to time it.
            limit: Rows of the page.
            **choice: Fields of the request.

        Returns:
            Answer: The page.

        Raises:
            None
        """
        return Answer(partial(catalog.interface_list, ask(limit=limit, **choice)), timed)

    found = {f"list by {s.value}": listed(timed=True, sort=s) for s in InterfaceSort}
    for s in (InterfaceSort.UTILIZATION, InterfaceSort.ATTENTION_UTILIZATION):
        found[f"WAN by {s.value}"] = listed(timed=True, sort=s, scope=wan)
    for s in InterfaceSort:
        found |= {f"list by {s.value}, {c.name}, from {offset}":
                  listed(sort=s, offset=offset, collector_id=c.id)
                  for c in index.collectors for offset in (50, last // 2, last)}  # fmt: skip
        found[f"one site by {s.value}"] = listed(sort=s, limit=500,
                                                 scope=InterfaceScope(site_id=site))  # fmt: skip
    found |= {f"{word.value} by {s.value}": listed(sort=s, state=word) for word in LinkWord
              for s in (InterfaceSort.TRAFFIC, InterfaceSort.ATTENTION)}  # fmt: skip
    return found


def rankings(network: Network) -> dict[str, Answer]:
    """Return both rankings: the default timed, and every window and collector compared.

    Args:
        network: The filled stores.

    Returns:
        dict[str, Answer]: By label.

    Raises:
        None
    """
    service = network.overview.rankings
    found = {}
    for name, rank in (("use", service.top_utilization), ("errors", service.top_errors)):
        found[f"ranking of {name}, new minute"] = Answer(rank, fresh=True)
        found[f"ranking of {name}, kept"] = Answer(rank)
        for collector in network.overview.catalog.inventory().collectors:
            for window in RankingWindow:
                request = RankingRequest(window=window, limit=100, collector_id=collector.id)
                label = f"ranking of {name}, {collector.name}, {window.value}"
                found[label] = Answer(partial(rank, request), timed=False)
    return found


def answers(network: Network) -> dict[str, Answer]:
    """Return every answer, the timed ones first.

    Args:
        network: The filled stores.

    Returns:
        dict[str, Answer]: By label.

    Raises:
        None
    """
    found = {"overview, new minute": Answer(network.overview.overview, fresh=True)}
    found |= {k: Answer(work) for k, work in views(network).items() if not k.startswith("copy")}
    for label, (widgets, for_one) in pages(network.overview).items():
        about = PageAbout.DEVICE if for_one else PageAbout.SET
        device = DeviceId(network.topology.devices[0]) if for_one else None
        page = dashboard(widgets=widgets, about=about, id=_PAGE)
        found[f"page: {label}"] = Answer(partial(network.pages.resolve, page, device_id=device))
    found |= lists(network) | rankings(network)
    return dict(sorted(found.items(), key=lambda item: not item[1].timed))


def differences(before: Any, now: Any, place: str = "") -> Iterator[str]:
    """Yield the places where two answers differ.

    Args:
        before: A part of the earlier answer, from JSON.
        now: The same part of this one.
        place: Where the part is.

    Returns:
        Iterator[str]: One line for each value that differs.

    Raises:
        None
    """
    if isinstance(before, dict) and isinstance(now, dict):
        for key in sorted(before.keys() | now.keys()):
            yield from differences(before.get(key), now.get(key), f"{place}.{key}")
    elif isinstance(before, list) and isinstance(now, list) and len(before) == len(now):
        for n, (old, new) in enumerate(zip(before, now, strict=True)):
            yield from differences(old, new, f"{place}[{n}]")
    elif before != now or type(before) is not type(now):
        yield f"    {place}: {str(before)[:80]} -> {str(now)[:80]}"


def run(network: Network, label: str, answer: Answer, runs: int) -> dict[str, Any]:
    """Work out one answer, and print its times.

    Args:
        network: The filled stores.
        label: What the answer is.
        answer: How to work it out.
        runs: How often to time it, after one run that warms up.

    Returns:
        dict[str, Any]: ``text``, the answer as JSON, and ``seconds``, each time.

    Raises:
        None
    """
    took, text = [], ""
    for _ in range(runs + 1 if answer.timed else 1):
        if answer.fresh:
            forget(network)
        started = time.perf_counter()
        text = json.dumps(to_jsonable(answer.work()))
        took.append(time.perf_counter() - started)
    if answer.timed:
        kept = took[1:] or took
        print(f"{label:44s} median {statistics.median(kept):6.2f} s  slowest {max(kept):6.2f} s"
              f"  first {took[0]:6.2f} s  {len(text) / 1024:6.0f} KiB", flush=True)  # fmt: skip
    return {"text": text, "seconds": took}


def compare(before: dict[str, Any], now: dict[str, Any]) -> int:
    """Print what differs between two runs.

    Args:
        before: The answers of the earlier run, by label.
        now: The answers of this one.

    Returns:
        int: How many answers differ, or are in one run alone.

    Raises:
        None
    """
    wrong = 0
    for label in sorted(before.keys() | now.keys()):
        old, new = before.get(label), now.get(label)
        if old is None or new is None:
            print(f"ONLY IN ONE RUN  {label}")
        elif old["text"] != new["text"]:
            print(f"DIFFERS  {label}")
            # A field that every row lacks or has anew is one kind, so it hides no other difference.
            kinds: dict[str, list[str]] = {}
            for line in differences(json.loads(old["text"]), json.loads(new["text"])):
                kinds.setdefault(re.sub(r"\[\d+\]", "[]", line.split(": ")[0]), []).append(line)
            for first, *more in list(kinds.values())[:_PLACES]:
                print(first + (f"  and {len(more)} more like it" if more else ""))
            if len(kinds) > _PLACES:
                print(f"    and {len(kinds) - _PLACES} more kinds")
        else:
            continue
        wrong += 1
    print(f"{len(now)} answers, {wrong} differ")
    return wrong


def main() -> int:
    """Fill the stores, or open those that a run left; time, save and compare the answers.

    Args:
        None

    Returns:
        int: Exit status: 1 when an answer differs from the earlier run.

    Raises:
        SystemExit: If an argument is not valid.
    """
    args = arguments("Time and compare the answers.", save=Path, against=Path, only=str,
                     unused=int)  # fmt: skip
    network = Network(args.directory, args.devices, args.minutes, args.ports, args.days)
    if not (args.directory / _ROUGH).exists():
        roughen(network)
        (args.directory / _ROUGH).touch()
    if args.unused and not (args.directory / _UNUSED).exists():
        print(f"{leave_unused(network, args.unused)} ports with a sample in staging")
        (args.directory / _UNUSED).write_text(f"{args.unused}\n", encoding="utf-8")
    print(f"{network}, {args.minutes} minutes, load {os.getloadavg()[0]:.0f} at the start")
    started = time.perf_counter()
    network.overview.catalog.inventory()
    print(f"first read of the inventory {time.perf_counter() - started:.2f} s", flush=True)
    found = {k: run(network, k, answer, args.runs) for k, answer in answers(network).items()
             if (args.only or "") in k}  # fmt: skip
    network.close()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    print(f"peak {peak} MiB, load {os.getloadavg()[0]:.0f} at the end")
    if args.save:
        args.save.write_text(json.dumps(found), encoding="utf-8")
    if args.against:
        before = json.loads(args.against.read_text(encoding="utf-8"))
        return min(compare({k: v for k, v in before.items() if (args.only or "") in k}, found), 1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
