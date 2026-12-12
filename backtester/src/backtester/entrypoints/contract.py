"""The v1 contract with `agents` (B4-api AC-31–AC-34, D-6): `contract/v1.json` holds the
agent-facing operations and the webhooks of the API's schema, every `$ref` resolved inline.

`python -m backtester.entrypoints.contract` prints how the file differs from the API and exits 1
when it does; `--write` rewrites the file, or refuses when the difference breaks the contract.
Only this command writes the file."""

from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path
from typing import Any, Literal

FILE = Path(__file__).resolve().parents[3] / "contract" / "v1.json"
WRITE = "uv run python -m backtester.entrypoints.contract --write"
STALE = f"contract/v1.json is stale: run {WRITE}"

OPERATIONS: tuple[tuple[str, str], ...] = (
    ("get", "/api/v1/health"),
    ("get", "/api/v1/strategy-types"),
    ("get", "/api/v1/strategies"),
    ("get", "/api/v1/strategies/{type}/{name}"),
    ("get", "/api/v1/runs"),
    ("get", "/api/v1/runs/{run_id}/summary"),
    ("get", "/api/v1/runs/{run_id}/trades"),
    ("get", "/api/v1/runs/compare"),
    ("get", "/api/v1/jobs"),
    ("get", "/api/v1/jobs/{job_id}"),
    ("get", "/api/v1/events"),
    ("post", "/api/v1/jobs"),
    ("post", "/api/v1/jobs/{job_id}/cancel"),
)

# "in": the consumer sends it (parameters, request bodies); "out": the consumer reads it.
Direction = Literal["in", "out"]


def app_schema() -> dict:
    from backtester.entrypoints.openapi import schema_text

    return json.loads(schema_text())


def subset(schema: dict) -> dict:
    """The operations of `OPERATIONS` the schema has, and its webhooks, with `$ref`s resolved."""
    paths: dict[str, dict] = {}
    for method, path in OPERATIONS:
        operation = schema.get("paths", {}).get(path, {}).get(method)
        if operation is not None:
            paths.setdefault(path, {})[method] = _resolve(operation, schema, ())
    return {
        "openapi": schema["openapi"],
        "info": {"title": "backtester agent contract", "version": "v1"},
        "paths": paths,
        "webhooks": _resolve(schema.get("webhooks", {}), schema, ()),
    }


def _resolve(node: Any, root: dict, seen: tuple[str, ...]) -> Any:
    if isinstance(node, list):
        return [_resolve(n, root, seen) for n in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if not isinstance(ref, str):
        return {k: _resolve(v, root, seen) for k, v in node.items()}
    if ref in seen:
        raise ValueError(f"recursive $ref {ref} can't be resolved inline")
    target: Any = root
    for part in ref.removeprefix("#/").split("/"):
        target = target[part.replace("~1", "/").replace("~0", "~")]
    resolved = _resolve(target, root, (*seen, ref))
    siblings = {k: _resolve(v, root, seen) for k, v in node.items() if k != "$ref"}
    return {**resolved, **siblings}


def text(contract: dict) -> str:
    return json.dumps(contract, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def breaks(old: dict, new: dict) -> list[str]:
    """One line `<METHOD> <path> <field>: <what>` per AC-32 break from `old` to `new`, both
    `subset` results. Webhook bodies are read by the consumer, so they compare as responses."""
    found: list[str] = []
    for group, body_direction in (("paths", "in"), ("webhooks", "out")):
        for path, operations in old.get(group, {}).items():
            for method, operation in operations.items():
                where = f"{method.upper()} {path}"
                after = new.get(group, {}).get(path, {}).get(method)
                if after is None:
                    found.append(f"{where}: operation removed")
                    continue
                reply: Direction = "in" if body_direction == "out" else "out"
                lines = _operation(operation, after, body_direction)
                for code, response in operation.get("responses", {}).items():
                    now = after.get("responses", {}).get(code)
                    field = f"response.{code}"
                    if now is None:
                        lines.append(f"{field}: removed")
                    else:
                        lines += _content(response, now, field, reply)
                found += [f"{where} {line}" for line in lines]
    return list(dict.fromkeys(found))  # an enum drop inside `anyOf` is seen twice


def _operation(old: dict, new: dict, body: Direction) -> list[str]:
    found: list[str] = []
    params = {(p["in"], p["name"]): p for p in new.get("parameters", [])}
    for p in old.get("parameters", []):
        field = f"{p['in']}.{p['name']}"
        now = params.get((p["in"], p["name"]))
        if now is None:
            found.append(f"{field}: removed")
            continue
        if now.get("required") and not p.get("required"):
            found.append(f"{field}: now required")
        found += _schema(p.get("schema", {}), now.get("schema", {}), field, "in")
    old_ids = {(p["in"], p["name"]) for p in old.get("parameters", [])}
    for key, p in params.items():
        if key not in old_ids and p.get("required"):
            found.append(f"{key[0]}.{key[1]}: now required")
    before, after = old.get("requestBody"), new.get("requestBody")
    if before is None:
        if after is not None and after.get("required") and body == "in":
            found.append("body: now required")
    elif after is None:
        found.append("body: removed")
    else:
        if body == "in" and after.get("required") and not before.get("required"):
            found.append("body: now required")
        found += _content(before, after, "body", body)
    return found


def _content(old: dict, new: dict, field: str, direction: Direction) -> list[str]:
    found: list[str] = []
    for media, item in old.get("content", {}).items():
        now = new.get("content", {}).get(media)
        if now is None:
            found.append(f"{field}: {media} removed")
        else:
            found += _schema(item.get("schema", {}), now.get("schema", {}), field, direction)
    return found


def _schema(old: dict, new: dict, field: str, direction: Direction) -> list[str]:
    old, new = _flat(old), _flat(new)
    before, after = _types(old), _types(new)
    if before != after:
        return [f"{field}: type {_show(before)} -> {_show(after)}"]
    found: list[str] = []
    old_values, new_values = _values(old), _values(new)
    if old_values is not None and new_values is not None:
        for value in sorted(old_values - new_values):
            found.append(f"{field}: enum value {value} dropped")
    old_props, new_props = old.get("properties", {}), new.get("properties", {})
    old_required, new_required = set(old.get("required", [])), set(new.get("required", []))
    for name, prop in old_props.items():
        if name not in new_props:
            found.append(f"{field}.{name}: removed")
            continue
        found += _schema(prop, new_props[name], f"{field}.{name}", direction)
        if direction == "out" and name in old_required and name not in new_required:
            found.append(f"{field}.{name}: no longer always present")
    if direction == "in":
        for name in sorted(new_required - old_required):
            found.append(f"{field}.{name}: now required")
    if isinstance(old.get("items"), dict) and isinstance(new.get("items"), dict):
        found += _schema(old["items"], new["items"], f"{field}[]", direction)
    extra_old, extra_new = old.get("additionalProperties"), new.get("additionalProperties")
    if isinstance(extra_old, dict) and isinstance(extra_new, dict):
        found += _schema(extra_old, extra_new, f"{field}{{}}", direction)
    found += _branches(old, new, field, direction)
    return found


def _branches(old: dict, new: dict, field: str, direction: Direction) -> list[str]:
    """Pairs `anyOf`/`oneOf` branches by the types they allow and compares each pair."""
    found: list[str] = []
    unused = list(new.get("anyOf", []) + new.get("oneOf", []))
    for branch in old.get("anyOf", []) + old.get("oneOf", []):
        kinds = _types(_flat(branch))
        match = next((b for b in unused if _types(_flat(b)) == kinds), None)
        if match is not None:
            unused.remove(match)
            found += _schema(branch, match, field, direction)
    return found


def _flat(schema: dict) -> dict:
    parts = schema.get("allOf")
    if not parts:
        return schema
    merged = {k: v for k, v in schema.items() if k != "allOf"}
    for part in parts:
        merged = {**_flat(part), **merged}
    return merged


def _types(schema: dict) -> frozenset[str]:
    """The JSON types a schema allows; empty when it allows any."""
    if "type" in schema:
        kind = schema["type"]
        return frozenset([kind] if isinstance(kind, str) else kind)
    if "const" in schema:
        return frozenset([_kind(schema["const"])])
    if "enum" in schema:
        return frozenset(_kind(v) for v in schema["enum"])
    branches = schema.get("anyOf", []) + schema.get("oneOf", [])
    if branches:
        kinds = [_types(_flat(b)) for b in branches]
        return frozenset() if not all(kinds) else frozenset().union(*kinds)
    if "properties" in schema:
        return frozenset(["object"])
    return frozenset()


def _values(schema: dict) -> set[str] | None:
    """The allowed values as JSON text, or None when any value of the types is allowed; a
    `null` branch adds `null`."""
    if "const" in schema:
        return {json.dumps(schema["const"])}
    if "enum" in schema:
        return {json.dumps(v) for v in schema["enum"]}
    branches = schema.get("anyOf", []) + schema.get("oneOf", [])
    if not branches:
        return None
    values: set[str] = set()
    for branch in branches:
        branch = _flat(branch)
        if _types(branch) == {"null"}:
            values.add("null")
            continue
        found = _values(branch)
        if found is None:
            return None
        values |= found
    return values


def _kind(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    return "array" if isinstance(value, list) else "object"


def _show(kinds: frozenset[str]) -> str:
    return "|".join(sorted(kinds)) or "any"


def problem(old: dict | None, new: dict) -> str | None:
    """Why the stored contract `old` doesn't match `new`, or None when it does."""
    if old is None:
        return f"contract/v1.json is missing: run {WRITE}"
    if old == new:
        return None
    found = breaks(old, new)
    if found:
        head = "contract/v1.json: the API breaks the v1 contract (add /api/v2 instead):"
        return "\n".join([head, *found])
    return STALE


def _stored(file: Path) -> dict | None:
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None


def main(argv: list[str], file: Path = FILE) -> int:
    if argv not in ([], ["--write"]):
        print("usage: python -m backtester.entrypoints.contract [--write]", file=sys.stderr)
        return 2
    old, new = _stored(file), subset(app_schema())
    found = breaks(old, new) if old is not None else []
    if argv == ["--write"]:
        if found:
            print("refused, the change breaks the v1 contract:", *found, sep="\n", file=sys.stderr)
            return 1
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text(new), encoding="utf-8")
        return 0
    message = problem(old, new)
    if message is None:
        print("contract/v1.json matches the API")
        return 0
    before = text(old).splitlines(keepends=True) if old is not None else []
    sys.stdout.writelines(
        difflib.unified_diff(before, text(new).splitlines(keepends=True), "contract/v1.json", "api")
    )
    print(message)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
