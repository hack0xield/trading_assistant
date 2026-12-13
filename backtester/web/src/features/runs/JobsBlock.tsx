import { useState } from "react";
import { useNavigate } from "react-router";
import {
  ApiError,
  type Job,
  retry,
  useAccess,
  useCancelJob,
  useJobLists,
  useRemoveJob,
} from "@/api/queries";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { type Key, type Translate, useT } from "@/lib/i18n";
import { browserZone, formatLocal, isoSeconds } from "@/lib/time";

const GLYPH: Record<string, Key> = {
  queued: "job_queued",
  running: "job_running",
  failed: "job_failed",
  cancelled: "job_cancelled",
};

const COLUMNS: Key[] = ["col_status", "col_strategy", "col_period", "col_error", "col_created"];

// C0 and C1 control characters but newline and tab (9.4).
// biome-ignore lint/suspicious/noControlCharactersInRegex: matching them is the point.
const CONTROL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g;
const escapeControls = (text: string) =>
  text.replace(CONTROL, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);

const created = (job: Job) => Date.parse(job.created_utc);

const refusal = (e: unknown, t: Translate) =>
  e instanceof ApiError && e.status !== null
    ? t("job_refused", { detail: e.detail ?? t("no_answer"), status: e.status })
    : t("no_answer");

/** Cancel… on a queued or running job, Remove… on a failed or cancelled one, each confirmed
 * first; a refusal stays in the dialog (B4-launcher AC-40, AC-44, DESIGN.md Dialogs). */
function JobAction({ job }: { job: Job }) {
  const t = useT();
  const cancel = useCancelJob();
  const remove = useRemoveJob();
  const kind = job.status === "queued" || job.status === "running" ? "cancel" : "remove";
  const action = kind === "cancel" ? cancel : remove;
  const [open, setOpen] = useState(false);
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) action.reset();
      }}
    >
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        {t(kind === "cancel" ? "job_cancel" : "job_remove")}
      </DialogTrigger>
      <DialogContent
        showCloseButton={false}
        className="border border-border-strong bg-surface shadow-[0_12px_32px_rgba(0,0,0,.24)] ring-0 sm:max-w-[460px]"
      >
        <DialogHeader>
          <DialogTitle translate="no" className="text-base font-semibold break-all">
            {t(kind === "cancel" ? "job_cancel_title" : "job_remove_title", { id: job.job_id })}
          </DialogTitle>
          <DialogDescription>
            {t(kind === "cancel" ? "job_cancel_body" : "job_remove_body")}
          </DialogDescription>
        </DialogHeader>
        {action.isError && (
          <p
            role="alert"
            className="rounded-sm bg-error-bg px-3 py-2 text-sm break-words text-error"
          >
            {refusal(action.error, t)}
          </p>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={() => setOpen(false)}>
            {t("job_keep")}
          </Button>
          <Button
            disabled={action.isPending}
            onClick={() => {
              const done = { onSuccess: () => setOpen(false) };
              if (kind === "cancel") cancel.mutate(job.job_id, done);
              else remove.mutate(job.job_id, done);
            }}
          >
            {t(kind === "cancel" ? "job_cancel_confirm" : "job_remove_confirm")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function JobRow({ job, zone }: { job: Job; zone: string }) {
  const t = useT();
  const navigate = useNavigate();
  const url = `/jobs/${encodeURIComponent(job.job_id)}`;
  const failed = job.status === "failed";
  const glyph = GLYPH[job.status];
  return (
    <TableRow
      tabIndex={0}
      aria-label={job.job_id}
      className="cursor-pointer hover:bg-surface-2 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
      onClick={() => navigate(url)}
      onKeyDown={(e) => {
        if (e.key === "Enter" && e.target === e.currentTarget) navigate(url);
      }}
    >
      <TableCell className={failed ? "text-error" : ""}>
        {glyph ? t(glyph) : <span translate="no">{job.status}</span>}
      </TableCell>
      <TableCell translate="no">{job.strategy}</TableCell>
      <TableCell className="tabular-nums">
        {job.from} – {job.to}
      </TableCell>
      <TableCell translate="no" className="max-w-96 truncate" title={job.error ?? undefined}>
        {failed && job.error !== null ? escapeControls(job.error) : ""}
      </TableCell>
      <TableCell className="tabular-nums">
        {formatLocal(isoSeconds(job.created_utc), zone)}
      </TableCell>
      {/* The dialog renders in a portal, but its events still bubble to the row in React. */}
      <TableCell
        className="text-right"
        onClick={(e) => e.stopPropagation()}
        onKeyDown={(e) => e.stopPropagation()}
      >
        <JobAction job={job} />
      </TableCell>
    </TableRow>
  );
}

/** The queued, running, failed and cancelled jobs, newest first, each opening its job page; no
 * block when there are none (B4-launcher AC-43, 6.15). */
function Jobs() {
  const t = useT();
  const zone = browserZone();
  const queries = useJobLists();
  const broken = queries.filter((q) => q.isError);
  if (broken.length > 0) {
    const e = broken[0]?.error;
    const status = e instanceof ApiError && e.status !== null ? String(e.status) : t("no_answer");
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center gap-3 rounded-md bg-error-bg px-3 py-2 text-sm text-error"
      >
        <span className="break-words">{t("load_error", { what: t("jobs_title"), status })}</span>
        <Button variant="outline" size="sm" onClick={() => retry(broken)}>
          {t("retry")}
        </Button>
      </div>
    );
  }
  if (queries.some((q) => !q.data)) return null;
  const jobs = queries
    .flatMap((q) => q.data?.jobs ?? [])
    .sort((a, b) => created(b) - created(a) || b.job_id.localeCompare(a.job_id));
  if (jobs.length === 0) return null;
  return (
    <section aria-labelledby="jobs-title" className="flex flex-col gap-2">
      <h2 id="jobs-title" className="flex flex-wrap items-baseline gap-2 text-base font-semibold">
        {t("jobs_title")}
        <span className="text-xs font-normal text-muted-foreground">{jobs.length}</span>
      </h2>
      <div className="overflow-x-auto rounded-md border bg-surface">
        <Table>
          <TableHeader>
            <TableRow>
              {COLUMNS.map((c) => (
                <TableHead key={c}>{t(c)}</TableHead>
              ))}
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {jobs.map((job) => (
              <JobRow key={job.job_id} job={job} zone={zone} />
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  );
}

/** The Jobs block above History, only where the API allows writes (AC-43, AC-46). */
export function JobsBlock() {
  const access = useAccess();
  return access.data === true ? <Jobs /> : null;
}
