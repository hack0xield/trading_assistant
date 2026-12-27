// The first row of a reply the assistant went on with by itself: what woke it
// (`A1-autonomous-analysis` AC-25; artboards WakeUp, WakeUpPhone). The note is the model's own
// text and shows as plain text only (spec 9.4).

import type { WakeJob, WakePart } from "../../api/types";
import { Row } from "./parts";

const GLYPHS: Record<string, string> = { done: "✓", failed: "✕", cancelled: "■" };

const LABEL = "type-label text-muted-foreground";

function Job({ job }: { job: WakeJob }) {
  const failed = job.status === "failed";
  const tone = failed ? "text-error" : undefined;
  return (
    <li className="flex min-h-6 flex-wrap items-center gap-x-2">
      <span aria-hidden="true" className={tone}>
        {GLYPHS[job.status ?? ""] ?? "◌"}
      </span>
      <span translate="no" className="type-mono text-foreground wrap-anywhere">
        job {job.job_id}
      </span>
      <span className={tone}>{job.status}</span>
      {/* At the right on desktop, under the job on phones. */}
      {job.error ? (
        <span className="ml-auto min-w-0 font-mono text-error wrap-anywhere max-md:ml-0 max-md:basis-full max-md:pl-5">
          {job.error}
        </span>
      ) : (
        job.run_id && (
          <span
            translate="no"
            className="ml-auto min-w-0 font-mono wrap-anywhere max-md:ml-0 max-md:basis-full max-md:pl-5"
          >
            run {job.run_id}
          </span>
        )
      )}
    </li>
  );
}

export function WakeUp({ wake }: { wake: WakePart }) {
  const total = wake.jobs.length;
  const ended = wake.jobs.filter((job) => job.status !== null).length;
  const note = wake.note.replace(/\s+/g, " ").trim().slice(0, 200);
  return (
    <Row
      summary={
        <>
          <span className="shrink-0 font-medium text-foreground">Woke up</span>{" "}
          <span className="min-w-0 truncate">
            {ended} of {total} {total === 1 ? "backtest" : "backtests"} ended
            {/* Opened, the note shows in full below. */}
            {note && <span className="group-open:hidden"> · {note}</span>}
          </span>
        </>
      }
    >
      <div className="ml-5 flex min-w-0 flex-col gap-2 pt-1 pb-2">
        <span className={LABEL}>Its note to itself</span>
        <p className="max-h-60 overflow-auto rounded-md bg-surface-2 px-2.5 py-2 leading-normal whitespace-pre-wrap wrap-anywhere max-md:text-sm">
          {wake.note}
        </p>
        <span className={LABEL}>Backtests it waited for</span>
        <ul className="max-h-60 overflow-auto rounded-md bg-surface-2 px-2.5 py-1 text-xs text-muted-foreground max-md:text-[13px]">
          {wake.jobs.map((job) => (
            <Job key={job.job_id} job={job} />
          ))}
        </ul>
      </div>
    </Row>
  );
}
