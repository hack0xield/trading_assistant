"""Which result cards a reply shows (`A1-backtests-in-chat` AC-12, AC-13), and what a
report-back says (AC-23, AC-27, AC-35); and the language of their run links
(`A1-settings` AC-15)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from assistant.domain.chats import CardPart, Part, SummaryError, ToolPart

JOB_TOOLS = frozenset({"run_backtest", "get_job"})
FINAL = frozenset({"done", "failed", "cancelled"})  # the states a job ends in
FIGURES = (
    "net_usd",
    "trades",
    "win_rate",
    "profit_factor",
    "avg_r",
    "max_drawdown_pct",
    "max_drawdown_usd",
)


def with_lang(link: str | None, lang: str) -> str | None:
    """`link` with `lang=` set to `lang` and the rest as it was; None stays None (`A1-settings`
    spec 6.5)."""
    if link is None:
        return None
    address, hash_mark, fragment = link.partition("#")
    path, _, query = address.partition("?")
    pairs = query.split("&") if query else []
    ours = f"lang={lang}"
    if any(p.partition("=")[0] == "lang" for p in pairs):
        pairs = [ours if p.partition("=")[0] == "lang" else p for p in pairs]
    else:
        pairs.append(ours)
    return f"{path}?{'&'.join(pairs)}{hash_mark}{fragment}"


def with_lang_links(value: Any, lang: str) -> Any:
    """A copy of the JSON `value` from `backtester` with `with_lang` applied to every `link`."""
    if isinstance(value, dict):
        return {
            key: with_lang(item, lang)
            if key == "link" and isinstance(item, str)
            else with_lang_links(item, lang)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [with_lang_links(item, lang) for item in value]
    return value


def job_answer(part: Part) -> dict[str, Any] | None:
    """The job a finished `run_backtest` or `get_job` call answered."""
    if part["type"] != "tool" or part["name"] not in JOB_TOOLS:
        return None
    return _result(part, "job_id")


def _result(part: ToolPart, key: str) -> dict[str, Any] | None:
    result = part["result"]
    done = part["status"] == "done" and isinstance(result, dict)
    return result if done and isinstance(result.get(key), str) else None


def _jobs(parts: Sequence[Part]) -> dict[str, tuple[int, str, dict[str, Any]]]:
    """By job ID: the place of its first answer, and its last answer with that call's ID."""
    jobs: dict[str, tuple[int, str, dict[str, Any]]] = {}
    for i, part in enumerate(parts):
        job = job_answer(part)
        if job is not None:
            first = jobs.get(job["job_id"], (i,))[0]
            jobs[job["job_id"]] = (first, part["id"], job)
    return jobs


def done_runs(parts: Sequence[Part]) -> list[str]:
    """The run IDs of the `done` job cards, whose figures come from their summaries (AC-15)."""
    runs = [
        job["run_id"]
        for _, _, job in _jobs(parts).values()
        if job.get("status") == "done" and isinstance(job.get("run_id"), str)
    ]
    return list(dict.fromkeys(runs))


def cards(
    parts: Sequence[Part],
    summaries: Mapping[str, dict[str, Any]],
    errors: Mapping[str, SummaryError],
    read_at: Mapping[str, str],
) -> list[CardPart]:
    """One card per job, with its last answer (AC-12), and one per backtest run read by
    `get_run_summary` that no job card shows (AC-13), in the order first read. `summaries` and
    `errors` are by run ID, `read_at` by tool call ID."""
    found: list[tuple[int, CardPart]] = []
    shown: set[str] = set()
    for job_id, (first, call_id, job) in _jobs(parts).items():
        run_id = job.get("run_id")
        if run_id:
            shown.add(run_id)
        done = job.get("status") == "done" and run_id is not None
        found.append(
            (
                first,
                CardPart(
                    type="card",
                    key=job_id,
                    job=job,
                    summary=summaries.get(run_id) if done else None,
                    summary_error=errors.get(run_id) if done else None,
                    read_at=read_at.get(call_id),
                ),
            )
        )
    runs: dict[str, tuple[int, dict[str, Any]]] = {}
    for i, part in enumerate(parts):
        if part["type"] != "tool" or part["name"] != "get_run_summary":
            continue
        run = _result(part, "run_id")
        if run is not None and run.get("mode") == "backtest" and run["run_id"] not in shown:
            runs[run["run_id"]] = (runs.get(run["run_id"], (i,))[0], run)
    for run_id, (first, run) in runs.items():
        card = CardPart(
            type="card",
            key=run_id,
            job=None,
            summary=run,
            summary_error=None,
            read_at=None,
        )
        found.append((first, card))
    return [card for _, card in sorted(found, key=lambda f: f[0])]


def shows_final(parts: Sequence[Part], job_id: str) -> bool:
    """Whether a card among `parts` shows the job's final state (AC-35)."""
    return any(
        p["type"] == "card"
        and p["key"] == job_id
        and p["job"] is not None
        and p["job"].get("status") in FINAL
        for p in parts
    )


def report_line(job: Mapping[str, Any]) -> str:
    """`DESIGN.md` "A message the assistant sends first"."""
    start = f"The backtest of {job.get('strategy')}"
    if job.get("status") == "done":
        return f"{start} finished."
    if job.get("status") == "cancelled":
        return f"{start} was cancelled."
    error = job.get("error") or job.get("error_code") or "unknown error"
    return f"{start} failed: {error.rstrip('.')}."


def notice_fields(card: CardPart) -> dict[str, Any]:
    """What the model sees of a report-back (AC-27)."""
    job = card["job"] or {}
    fields: dict[str, Any] = {
        name: job.get(name) for name in ("strategy", "status", "run_id", "link", "error")
    }
    summary, unread = card["summary"], card["summary_error"]
    if summary is not None:
        metrics = summary.get("metrics") or {}
        fields["figures"] = {name: metrics.get(name) for name in FIGURES}
        fields["figures"]["warnings"] = summary.get("warnings")
    elif unread is not None:
        fields["figures"] = f"could not be read: {unread['reason']}"
    return fields
