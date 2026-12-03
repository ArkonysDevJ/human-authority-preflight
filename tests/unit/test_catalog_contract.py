"""Unit tests for R13 (E1-P8): the published request_operation contract declares the catalog.

No database. The schema and the description are read through the public surface (the SDK
``list_tools`` and ``TOOL_SCHEMAS``); the four bad requests run through the real handler
against the fake connections of ``tests.unit.test_public_contract``.
"""

import asyncio
import importlib.util
import re
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest.mock import patch

import jsonschema
import pytest

from hap.catalog import CATALOG
from hap.mcp_server import main as server
from hap.mcp_server import tools
from tests.unit.test_persistence import FakeConn
from tests.unit.test_public_contract import assert_shape, call, orphans

# What e2-tui-p5-close replied for each of the four bad requests (recorded before the change).
REJECTION = {
    "request_id": None,
    "operation": None,
    "params": None,
    "status": None,
    "created_at": None,
    "expires_at": None,
    "result": None,
    "outcome": "rejected",
    "reason": "invalid input",
}

# name -> (arguments, label of the orphan record recorded at e2-tui-p5-close)
BAD_REQUESTS: dict[str, tuple[dict[str, Any], str]] = {
    "unknown operation": ({"operation": "reset", "params": {}}, "reset"),
    "invalid counter": ({"operation": "increment", "params": {"counter": "C"}}, "increment"),
    "extra key in params": (
        {"operation": "increment", "params": {"counter": "A", "extra": 1}},
        "increment",
    ),
    "missing counter": ({"operation": "increment", "params": {}}, "increment"),
}

DESCRIPTION = (
    "Create a pending operation request. A human approves or denies it in the console. "
    "Catalog: increment(counter: A | B)."
)


def published() -> dict[str, Any]:
    tool = {t.name: t for t in asyncio.run(server.list_tools())}["request_operation"]
    dumped: dict[str, Any] = tool.model_dump()
    return dumped


def published_schema() -> dict[str, Any]:
    schema = published()["inputSchema"]
    assert isinstance(schema, dict)
    return schema


def params_rules(schema: dict[str, Any]) -> dict[str, Any]:
    """Map operation name -> params schema, read from the ``allOf`` of ``if``/``then``."""
    rules: dict[str, Any] = {}
    for entry in schema.get("allOf", []):
        name = entry["if"]["properties"]["operation"]["const"]
        rules[name] = entry["then"]["properties"]["params"]
    return rules


def load_probe(module: ModuleType) -> ModuleType:
    """Execute a fresh copy of a module under another name, as at an import."""
    spec = importlib.util.spec_from_file_location("probe_" + module.__name__, module.__file__)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    return probe


# ---- the published schema declares the catalog ---------------------------------------------------


def test_operation_enum_is_the_sorted_catalog() -> None:
    schema = published_schema()
    assert schema["properties"]["operation"] == {"type": "string", "enum": sorted(CATALOG)}


def test_each_operation_has_its_catalog_params_rule() -> None:
    schema = published_schema()
    rules = params_rules(schema)
    assert sorted(rules) == sorted(CATALOG)
    for name, definition in CATALOG.items():
        assert rules[name] == definition["params_schema"]


def test_the_closed_object_shape_is_kept() -> None:
    schema = published_schema()
    assert schema["type"] == "object"
    assert schema["required"] == ["operation", "params"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["params"] == {"type": "object"}
    assert set(schema["properties"]) == {"operation", "params"}


def test_the_schema_is_enforced_and_published_as_the_same_object() -> None:
    assert tools.TOOL_SCHEMAS["request_operation"] is tools.REQUEST_OPERATION_SCHEMA
    assert published_schema() == tools.TOOL_SCHEMAS["request_operation"]


def test_the_schema_is_valid_json_schema_2020_12() -> None:
    jsonschema.Draft202012Validator.check_schema(published_schema())


def test_the_schema_is_derived_from_the_catalog_not_written_by_hand() -> None:
    extra = {
        "params_schema": {
            "type": "object",
            "properties": {"amount": {"type": "integer"}},
            "required": ["amount"],
            "additionalProperties": False,
        },
        "permanent_failures": [],
    }
    with patch.dict(CATALOG, {"decrement": extra}):
        probe = load_probe(tools)
        schema = probe.TOOL_SCHEMAS["request_operation"]
        assert schema["properties"]["operation"].get("enum") == ["decrement", "increment"]
        rules = params_rules(schema)
        assert rules["decrement"] == extra["params_schema"]
        assert rules["increment"] == CATALOG["increment"]["params_schema"]
        validator = jsonschema.Draft202012Validator(schema)
        assert validator.is_valid({"operation": "decrement", "params": {"amount": 1}})
        assert not validator.is_valid({"operation": "decrement", "params": {"counter": "A"}})
        assert not validator.is_valid({"operation": "increment", "params": {"amount": 1}})


def test_the_description_is_derived_from_the_catalog_too() -> None:
    extra = {
        "params_schema": {
            "type": "object",
            "properties": {"amount": {"type": "integer"}},
            "required": ["amount"],
            "additionalProperties": False,
        },
        "permanent_failures": [],
    }
    with patch.dict(CATALOG, {"decrement": extra}):
        description = published()["description"]
    assert "decrement" in description and "increment" in description


def test_the_other_two_schemas_do_not_change() -> None:
    uuid_schema = {
        "type": "object",
        "properties": {"request_id": {"type": "string", "format": "uuid"}},
        "required": ["request_id"],
        "additionalProperties": False,
    }
    assert tools.GET_REQUEST_SCHEMA == uuid_schema
    assert tools.EXECUTE_REQUEST_SCHEMA == uuid_schema
    assert set(tools.TOOL_SCHEMAS) == {"request_operation", "get_request", "execute_request"}


# ---- the four bad requests are rejected at the schema step with the same observable result -------


@pytest.mark.parametrize("case", list(BAD_REQUESTS))
def test_bad_request_fails_the_published_schema(case: str) -> None:
    arguments, _ = BAD_REQUESTS[case]
    validator = jsonschema.Draft202012Validator(tools.TOOL_SCHEMAS["request_operation"])
    assert not validator.is_valid(arguments)


@pytest.mark.parametrize("case", list(BAD_REQUESTS))
def test_bad_request_never_reaches_request_creation(tmp_path: Path, case: str) -> None:
    arguments, _ = BAD_REQUESTS[case]
    with patch.object(tools, "create_request") as creation:
        call(tmp_path, "request_operation", arguments, FakeConn("pending"))
    creation.assert_not_called()


@pytest.mark.parametrize("case", list(BAD_REQUESTS))
def test_bad_request_reply_and_orphan_record_equal_the_recorded_ones(
    tmp_path: Path, case: str
) -> None:
    arguments, label = BAD_REQUESTS[case]
    conn = FakeConn("pending")
    reply = call(tmp_path, "request_operation", arguments, conn)
    assert_shape(reply)
    assert reply == REJECTION
    records = orphans(conn)
    assert len(records) == 1
    request_id, operation, outcome = records[0][2]
    assert operation == label
    assert outcome == "rejected"
    assert request_id and request_id != "00000000-0000-0000-0000-000000000000"
    texts = [t for _, t in conn.statements()]
    assert not any("INSERT INTO hap.requests" in t for t in texts)
    assert not any("hap.invocation_history" in t for t in texts)
    assert not any("UPDATE" in t for t in texts)
    assert len(conn.positions("commit")) == 1
    assert not conn.positions("rollback")


# ---- valid requests still pass ----------------------------------------------------------


@pytest.mark.parametrize("counter", ["A", "B"])
def test_valid_increment_passes_the_schema_and_reaches_request_creation(
    tmp_path: Path, counter: str
) -> None:
    arguments = {"operation": "increment", "params": {"counter": counter}}
    validator = jsonschema.Draft202012Validator(tools.TOOL_SCHEMAS["request_operation"])
    assert validator.is_valid(arguments)
    conn = FakeConn("pending")
    with patch.object(tools, "create_request", wraps=tools.create_request) as creation:
        reply = call(tmp_path, "request_operation", arguments, conn)
    creation.assert_called_once()
    assert reply["outcome"] == "created" and reply["status"] == "pending"
    assert reply["params"] == {"counter": counter}
    assert not orphans(conn)
    assert any("INSERT INTO hap.requests" in t for _, t in conn.statements())


# ---- the tool description ---------------------------------------------------------------


def test_request_operation_description_names_the_catalog() -> None:
    description = published()["description"]
    for name in CATALOG:
        assert name in description
    assert description == DESCRIPTION


def test_request_operation_description_has_no_secret_path_or_decision_word() -> None:
    description = published()["description"]
    assert description != "Create a pending operation request"
    lowered = description.lower()
    for word in ("password", "secret", "hap_secret", "decide"):
        assert word not in lowered
    assert not re.search(r"[A-Za-z]:[\\/]", description)
    assert not re.search(r"(^|\s)/[\w.-]+/", description)


def test_the_other_two_descriptions_do_not_change() -> None:
    tools_by_name = {t.name: t for t in asyncio.run(server.list_tools())}
    assert tools_by_name["get_request"].description == "Get current state of a request"
    assert tools_by_name["execute_request"].description == "Execute an approved request"
    assert set(tools_by_name) == {"request_operation", "get_request", "execute_request"}
