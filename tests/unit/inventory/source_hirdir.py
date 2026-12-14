"""A hirdir that takes reports, held to hirdir's own OpenAPI document (CFG-023, E.43).

``FakeHirdir`` answers the import routes as hirdir 0.9.23 does. It checks each
request that it gets, and each answer that it gives, against the routes cut out
of hirdir's ``contract/openapi.json`` (``tests/fixtures/hirdir``). So a test that
passes here says something of the real one.

Dependencies:
    tests.unit.lifecycle.helpers: The HTTPS server.

Example:
    >>> fits({"hid": 1}, {"type": "object", "properties": {"hid": {"type": "string"}}})
    ['.hid: 1 is no string']
"""

import json
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from tests.unit.lifecycle.helpers import HttpsServer, Route

SPEC = json.loads((Path(__file__).parents[2] / "fixtures/hirdir/imports-openapi.json").read_text())
JOB = "0199aaaa-6c1f-7a10-8b2c-00000000000{}"
_TYPES: dict[str, Any] = {"string": str, "integer": int, "boolean": bool, "array": list,
                          "object": dict, "null": type(None)}  # fmt: skip


def schema_of(name: str) -> dict[str, Any]:
    """Return one of hirdir's schemas.

    Args:
        name: Such as ``ItemPatch``.

    Returns:
        dict[str, Any]: The schema.

    Raises:
        KeyError: If the fixture doesn't hold it.
    """
    return SPEC["components"]["schemas"][name]


def fits(value: Any, schema: dict[str, Any], at: str = "") -> list[str]:
    """Check a value against a schema, as far as hirdir's document uses the language.

    Args:
        value: The value.
        schema: The schema.
        at: Where the value is, for the messages.

    Returns:
        list[str]: What is wrong.

    Raises:
        None
    """
    if "$ref" in schema:
        return fits(value, schema_of(schema["$ref"].split("/")[-1]), at)
    if "anyOf" in schema:
        found = [fits(value, one, at) for one in schema["anyOf"]]
        return [] if [] in found else found[0]
    kind = schema.get("type")
    if kind and (not isinstance(value, _TYPES[kind])
                 or (kind == "integer" and isinstance(value, bool))):  # fmt: skip
        return [f"{at}: {value!r} is no {kind}"]
    return _limits(value, schema, at) + _parts(value, schema, at)


def _limits(value: Any, schema: dict[str, Any], at: str) -> list[str]:
    """Check what a schema says of one value by itself.

    Args:
        value: The value, of the right type.
        schema: The schema.
        at: Where the value is.

    Returns:
        list[str]: What is wrong.

    Raises:
        None
    """
    wrong = []
    if value not in schema.get("enum", [value]) or value != schema.get("const", value):
        wrong.append(f"{at}: {value!r} is not one of the words")
    if isinstance(value, str) and len(value) > schema.get("maxLength", len(value)):
        wrong.append(f"{at}: too long")
    if schema.get("format") == "date-time" and datetime.fromisoformat(value).tzinfo is None:
        wrong.append(f"{at}: a time without a zone")
    return wrong


def _parts(value: Any, schema: dict[str, Any], at: str) -> list[str]:
    """Check what is inside a list or an object.

    Args:
        value: The value, of the right type.
        schema: The schema.
        at: Where the value is.

    Returns:
        list[str]: What is wrong.

    Raises:
        None
    """
    if isinstance(value, list):
        return [w for n, v in enumerate(value) for w in fits(v, schema["items"], f"{at}[{n}]")]
    if not isinstance(value, dict):
        return []
    known = schema.get("properties", {})
    wrong = [f"{at}.{name}: missing" for name in schema.get("required", []) if name not in value]
    for name, inner in value.items():
        if name in known:
            wrong += fits(inner, known[name], f"{at}.{name}")
        elif schema.get("additionalProperties") is False:
            wrong.append(f"{at}.{name}: unknown")
    return wrong


def job(entity: str, rows: int, **fields: Any) -> dict[str, Any]:
    """Make what hirdir says of its work on a file.

    Args:
        entity: The kind of file.
        rows: How many rows it has.
        **fields: Fields to replace.

    Returns:
        dict[str, Any]: An ``ImportJobOut``.

    Raises:
        None
    """
    blank = dict.fromkeys(("file_name", "file_sha256", "skip_rejected", "system_hid", "system",
                           "not_reported_held", "failure", "applied_at", "applied_by",
                           "applied_by_name", "created_by", "created_by_name"))  # fmt: skip
    counts = dict.fromkeys(("rows_previewed", "created", "updated", "unchanged", "unmatched",
                            "rejected", "rows_done", "applied", "stale", "not_reported"),
                           0)  # fmt: skip
    return {"hid": JOB.format(1), "source": "file", "entity": entity, "mode": "update",
            "status": "previewed", "row_count": rows, "complete": True, "unmatched_first": [],
            "not_reported_first": [], "created_at": "2026-12-13T12:00:00Z", **blank, **counts,
            } | fields  # fmt: skip


class FakeHirdir:
    """hirdir's imports, as far as a report uses them.

    Attributes:
        system: The short name that vakr has there.
        files: The envelopes that were sent, in order.
        queries: The query of each preview.
        applied: How often an apply was asked for.
        looks: How many times the work is still going on when vakr looks, before each end.
        refused: The reason by the row's ``hid``, for rows that hirdir rejects.
        unknown: hirdir's note by the row's ``hid``, for rows that find no record.
        fields: Fields of the finished work to replace, such as ``not_reported``.
        wrong: What did not fit hirdir's document; a test checks that it is empty.
        instead: An answer by step (``preview``, ``apply``, ``job``, ``rows``), given in place
            of the right one: one route, or several in turn.
    """

    def __init__(self, server: HttpsServer) -> None:
        """Answer every import route of a server.

        Args:
            server: The server.

        Returns:
            None

        Raises:
            None
        """
        server.answers[:] = [self.answer]
        self.system = "vakr"
        self.files: list[dict[str, Any]] = []
        self.queries: list[dict[str, str]] = []
        self.applied = 0
        self.looks = 0
        self.refused: dict[str, str] = {}
        self.unknown: dict[str, str] = {}
        self.fields: dict[str, Any] = {}
        self.instead: dict[str, list[Route]] = {}
        self.wrong: list[str] = []
        self._left = 0
        self._status = ""

    def answer(self, method: str, path: str, body: bytes, headers: Mapping[str, str]) -> Route:
        """Answer one request.

        Args:
            method: ``GET`` or ``POST``.
            path: The path and the query.
            body: What was sent.
            headers: The headers. hirdir refuses a file that doesn't say what it is.

        Returns:
            Route: hirdir's answer, or a 500 for a request that doesn't fit its document.

        Raises:
            None
        """
        parts = urlsplit(path)
        steps = {"preview": "/preview", "apply": "/{hid}/apply", "rows": "/{hid}/rows"}
        step = next((s for s in steps if parts.path.endswith(f"/{s}")), "job")
        if queue := self.instead.get(step):
            return queue.pop(0)
        try:
            spec = SPEC["paths"]["/api/v1/imports" + steps.get(step, "/{hid}")][method.lower()]
            query = dict(parse_qsl(parts.query))
            assert self._query_fits(query, spec) == []
            assert step != "preview" or headers["Content-Type"] == "application/json"
            assert query.get("system", self.system) == self.system
            status, found = getattr(self, f"_{step}")(query, body)
            answers = spec["responses"][str(status)]["content"]["application/json"]["schema"]
            assert fits(found, answers) == []
        except (AssertionError, KeyError) as exc:
            self.wrong.append(f"{method} {path}: {exc!r}")
            return Route(500, b"{}")
        return Route(status, json.dumps(found).encode())

    @staticmethod
    def _query_fits(query: dict[str, str], spec: dict[str, Any]) -> list[str]:
        """Check the query of a request.

        Args:
            query: The query.
            spec: The route.

        Returns:
            list[str]: What is wrong.

        Raises:
            KeyError: If hirdir doesn't know a name.
        """
        known = {p["name"]: p["schema"] for p in spec["parameters"] if p["in"] == "query"}
        typed = {"true": True, "false": False}
        return [w for name, text in query.items()
                for w in fits(typed.get(text, int(text) if text.isdigit() else text), known[name],
                              name)]  # fmt: skip

    def _work(self, ends: str) -> dict[str, Any]:
        """Say how far the work is, one look nearer to its end.

        Args:
            ends: The status at its end.

        Returns:
            dict[str, Any]: The job.

        Raises:
            None
        """
        rows = self.files[-1]["records"]
        going = {"previewed": "previewing", "applied": "applying"}[ends]
        self._status = going if self._left > 0 else ends
        self._left -= 1
        done = self.fields if self._status == "applied" else {}
        return job(self.files[-1]["entity"], len(rows), status=self._status,
                   hid=JOB.format(len(self.files))) | done  # fmt: skip

    def _preview(self, query: dict[str, str], body: bytes) -> tuple[int, dict[str, Any]]:
        """Take a file.

        Args:
            query: The query.
            body: The file.

        Returns:
            tuple[int, dict[str, Any]]: The status and the preview.

        Raises:
            AssertionError: If the file is not one that hirdir takes.
        """
        sent = json.loads(body)
        route = SPEC["paths"]["/api/v1/imports/preview"]["post"]
        envelope = route["requestBody"]["content"]["application/json"]["schema"]
        assert fits(sent, envelope) == []
        kind = {"items": "ItemPatch", "device_groups": "DeviceGroupPatch"}[sent["entity"]]
        known = schema_of(kind)["properties"] | schema_of("RegistrationCreate")["properties"]
        columns = {"type": "object", "properties": known | {"hid": {"type": "string"}},
                   "additionalProperties": False, "required": ["hid", "external_id"]}  # fmt: skip
        assert [w for row in sent["records"] for w in fits(row, columns)] == []
        assert sent["records"], "hirdir refuses a complete file with no rows"
        self.files.append(sent)
        self.queries.append(query)
        self._left = self.looks
        found = self._work("previewed")
        return (202 if self._status == "previewing" else 201), {
            "job": found, "rows": [], "not_reported_first": [], "unmatched_first": []}  # fmt: skip

    def _apply(self, query: dict[str, str], _: bytes) -> tuple[int, dict[str, Any]]:
        """Start to apply the last file.

        Args:
            query: The query.
            _: Nothing is sent.

        Returns:
            tuple[int, dict[str, Any]]: The status and the job.

        Raises:
            AssertionError: If rejected rows would block the others.
        """
        assert query == {"skip_rejected": "true"}
        assert self._status == "previewed"
        self.applied += 1
        self._left = self.looks
        return 202, self._work("applied") | {"status": "queued"}

    def _job(self, _query: dict[str, str], _: bytes) -> tuple[int, dict[str, Any]]:
        """Say how far the work is.

        Args:
            _query: None.
            _: Nothing is sent.

        Returns:
            tuple[int, dict[str, Any]]: The status and the job.

        Raises:
            None
        """
        return 200, self._work("applied" if self.applied == len(self.files) else "previewed")

    def _rows(self, query: dict[str, str], _: bytes) -> tuple[int, dict[str, Any]]:
        """List the rows with one outcome.

        Args:
            query: The outcome and how many.
            _: Nothing is sent.

        Returns:
            tuple[int, dict[str, Any]]: The status and a page.

        Raises:
            None
        """
        outcome = query["applied_outcome"]
        lost = outcome == "unmatched"
        picked = self.unknown if lost else self.refused
        rows = [{"row": n, "outcome": outcome, "record_hid": None, "key": row["hid"],
                 "changes": [], "applied_outcome": outcome, "reasons": [],
                 "notes": list(filter(None, [picked[row["hid"]]])) if lost else [],
                 "applied_reasons": [] if lost else [
                     {"field": "external_id", "message": picked[row["hid"]]}]}
                for n, row in enumerate(self.files[-1]["records"], 1)
                if row["hid"] in picked]  # fmt: skip
        limit = int(query["limit"])
        return 200, {"items": rows[:limit], "total": len(rows), "limit": limit, "offset": 0}
