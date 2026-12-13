"""The run record's hash and the versions a rerun pins (B1-run-store AC-13, AC-19, AC-20)."""

from __future__ import annotations

import copy
import hashlib
import itertools
import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

# Keys that differ between two runs of the same inputs; the hash leaves them out (AC-13).
HASH_EXCLUDED = (
    "run_id",
    "created_utc",
    "requester",
    "app_version",
    "rerun_of",
    "origin",
    "record_sha256",
)


def sha256_json(obj: object) -> str:
    """SHA-256 of the canonical JSON of `obj`."""
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def record_sha256(record: dict) -> str:
    return sha256_json({k: v for k, v in record.items() if k not in HASH_EXCLUDED})


def candidate_sha256s(record: dict, varying: Collection[str]) -> list[str]:
    """The `record_sha256` of the record for each true/false combination of `earliest_used` over
    the `datasets` entries named in `varying`; the other entries keep their flags. The engine
    sets these flags as it reads, so before it runs they are only known to be one of these
    (B4-jobs AC-29, D-4): 2^k hashes, one when `varying` is empty."""
    names = sorted({d["name"] for d in record.get("datasets", []) if d.get("name") in set(varying)})
    out = []
    for flags in itertools.product((False, True), repeat=len(names)):
        chosen = dict(zip(names, flags, strict=True))
        copied = copy.deepcopy(record)
        for d in copied.get("datasets", []):
            if d.get("name") in chosen:
                d["earliest_used"] = chosen[d["name"]]
        out.append(record_sha256(copied))
    return out


@dataclass(frozen=True)
class Pins:
    """The versions a run read: M1 months of one profile and symbol as month -> (version,
    sha256), and datasets as name -> (profile, version, rows_sha256) (AC-19, AC-20)."""

    profile_id: str
    symbol: str
    months: Mapping[str, tuple[int, str]] = field(default_factory=dict)
    datasets: Mapping[str, tuple[str, int, str]] = field(default_factory=dict)


def pins_from_record(record: dict) -> Pins:
    """The pins of a stored record; a key it lacks gives empty maps, and a malformed entry is
    skipped, so the run reads as `bt run` does (6.11, 6.16)."""

    def mapping(value: object) -> dict:
        return value if isinstance(value, dict) else {}

    def items(value: object) -> list:
        return value if isinstance(value, list) else []

    def version(value: object) -> bool:
        return type(value) is int and value >= 1

    def text(value: object) -> str:
        return value if isinstance(value, str) else ""

    months = {
        m["month"]: (m["version"], m["sha256"])
        for m in items(mapping(record.get("data_snapshot")).get("months"))
        if isinstance(m, dict)
        and m.get("stored") is True
        and version(m.get("version"))
        and isinstance(m.get("month"), str)
        and isinstance(m.get("sha256"), str)
    }
    datasets = {
        d["name"]: (d["profile"], d["version"], d["rows_sha256"])
        for d in items(record.get("datasets"))
        if isinstance(d, dict)
        and isinstance(d.get("name"), str)
        and isinstance(d.get("profile"), str)
        and version(d.get("version"))
        and isinstance(d.get("rows_sha256"), str)
    }
    return Pins(
        text(mapping(record.get("broker_profile")).get("id")),
        text(mapping(record.get("instrument")).get("symbol")),
        months,
        datasets,
    )


FIELD = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")


class SetError(Exception):
    """A `--set` argument is unusable (AC-25). One line of text."""


def apply_sets(config: dict, sets: list[str], run_id: str) -> dict:
    """A copy of `config` with each `<field>=<value>` applied: the value is read as JSON, else
    it is a string; the field is a dot-separated path that must exist (AC-17, AC-25)."""
    out = copy.deepcopy(config)
    for item in sets:
        path, sep, text = item.partition("=")
        if not sep or not FIELD.fullmatch(path):
            raise SetError("--set must be <field>=<value>")
        try:
            value = json.loads(text)
        except ValueError:
            value = text
        *parents, last = path.split(".")
        node = out
        for key in parents:
            node = node.get(key) if isinstance(node, dict) else None
        if not isinstance(node, dict) or last not in node:
            raise SetError(f"--set {path}: no such field in the config of {run_id}")
        node[last] = value
    return out


def version_changes(record: dict, current: Mapping[str, object]) -> list[str]:
    """One `warning: <what> <stored>, now <current>` line per version of the record that differs
    from `current` (keys `engine_version`, `strategy_version`, `fill_model_version`,
    `app_version`); `none` stands for a version the record lacks (AC-22)."""
    stored = {
        "engine_version": record.get("engine_version"),
        "strategy_version": (record.get("strategy") or {}).get("version"),
        "fill_model_version": (record.get("fill_model") or {}).get("version"),
        "app_version": record.get("app_version"),
    }
    labels = {
        "engine_version": "engine version",
        "strategy_version": "strategy type version",
        "fill_model_version": "fill model version",
        "app_version": "app_version",
    }
    lines = []
    for key, label in labels.items():
        old = stored[key]
        if old is None or str(old) != str(current[key]):
            shown = "none" if old is None else old
            lines.append(f"warning: {label} {shown}, now {current[key]}")
    return lines
