"""The tools the model may call (`A0-runtime` AC-17, spec 6.5, 9.2).

A tool takes no trader ID from the model: the loop passes the trader in the context (plan 1.2).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

log = logging.getLogger("assistant.tools")

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
JSON_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
}


@dataclass(frozen=True)
class ToolContext:
    trader_id: str
    now: datetime


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]  # the JSON Schema subset `schema_error` checks
    run: Callable[[dict[str, Any], ToolContext], Any]  # a JSON value


def current_time(args: dict[str, Any], context: ToolContext) -> dict[str, str]:
    """AC-17."""
    t = context.now.astimezone(UTC)
    return {
        "date": t.date().isoformat(),
        "time": t.strftime("%H:%M:%S"),
        "weekday": WEEKDAYS[t.weekday()],
        "timezone": "UTC",
    }


CURRENT_TIME = Tool(
    name="current_time",
    description="The current date, time and weekday in UTC.",
    input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    run=current_time,
)

TOOLS: tuple[Tool, ...] = (CURRENT_TIME,)


def definitions(tools: Sequence[Tool]) -> list[dict[str, Any]]:
    return [
        {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        for t in tools
    ]


def schema_error(value: Any, schema: dict[str, Any], at: str = "arguments") -> str | None:
    """Why `value` does not fit `schema`, or None. Checks `type`, `enum`, `properties`,
    `required`, `additionalProperties: false` and `items`."""
    kind = schema.get("type")
    if kind is not None:
        fits = isinstance(value, JSON_TYPES[kind]) and not (
            isinstance(value, bool) and kind in ("integer", "number")
        )
        if not fits:
            return f"{at} must be of type {kind}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{at} must be one of {schema['enum']}"
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                return f"{at} lack {name}"
        for name, item in value.items():
            if name in properties:
                error = schema_error(item, properties[name], f"{at}.{name}")
                if error:
                    return error
            elif schema.get("additionalProperties") is False:
                return f"{at} has no field {name}"
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            error = schema_error(item, schema["items"], f"{at}[{i}]")
            if error:
                return error
    return None


def run_tool(
    tools: Sequence[Tool], name: str, args: Any, context: ToolContext
) -> tuple[Literal["done", "failed"], Any]:
    """The tool's result, or the error the model gets for an unknown tool, arguments that do not
    fit its schema (spec 6.5) or a tool that failed."""
    tool = next((t for t in tools if t.name == name), None)
    if tool is None:
        return "failed", {"error": f"there is no tool {name}"}
    error = schema_error(args, tool.input_schema)
    if error:
        return "failed", {"error": f"invalid arguments: {error}"}
    try:
        return "done", tool.run(args, context)
    except Exception:
        log.exception("tool %s failed trader=%s", name, context.trader_id)
        return "failed", {"error": "the tool failed"}
