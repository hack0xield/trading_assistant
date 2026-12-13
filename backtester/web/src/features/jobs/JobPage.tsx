import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  ApiError,
  type Job,
  type JobRequest,
  retry,
  useAccess,
  useCancelJob,
  useJob,
  useJobs,
  useRemoveJob,
  useSubmitJob,
} from "@/api/queries";
import { SaveConfigDialog } from "@/components/SaveConfigDialog";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { type Translate, useT } from "@/lib/i18n";
import { browserZone, formatLocal, isoSeconds } from "@/lib/time";
import { editedKeys, escapeControls, months, percent, queuePosition, resend } from "./progress";

const LIVE = ["queued", "running"];

const refusal = (e: unknown, t: Translate) =>
  e instanceof ApiError && e.status !== null
    ? t("job_refused", { detail: e.detail ?? t("no_answer"), status: e.status })
    : t("no_answer");

const list = (v: unknown) =>
  Array.isArray(v) ? v.filter((x) => typeof x === "string").join(", ") : "";

const typeOf = (job: Job) =>
  typeof job.config.type === "string" ? job.config.type : (job.strategy.split("/")[0] ?? "");

const strategyLink = (type: string, name?: string) =>
  `/strategies/${encodeURIComponent(type)}${name ? `/${encodeURIComponent(name)}` : ""}`;

function Loading() {
  const t = useT();
  return (
    <div role="status" aria-busy="true" aria-label={t("loading")} className="flex flex-col gap-3">
      <Skeleton className="h-6 w-80" />
      <Skeleton className="h-32 w-full max-w-[1080px]" />
    </div>
  );
}

/** Cancel… or Remove… and its confirmation; a refusal stays in the dialog with its reason
 * (AC-40, AC-44, DESIGN.md Dialogs). */
function Confirm({
  job,
  kind,
  onDone,
}: {
  job: Job;
  kind: "cancel" | "remove";
  onDone: () => void;
}) {
  const t = useT();
  const cancel = useCancelJob();
  const remove = useRemoveJob();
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
      <DialogTrigger render={<Button variant="outline" />}>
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
              const done = {
                onSuccess: () => {
                  setOpen(false);
                  onDone();
                },
              };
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

/** `◌ Queued · <n> in line`, counting the queued jobs created before this one (AC-37). */
function QueuedStatus({ job }: { job: Job }) {
  const t = useT();
  const queued = useJobs("queued");
  if (!queued.data) return <>{t("job_queued")}</>;
  return <>{t("job_queued_in_line", { n: queuePosition(job, queued.data.jobs) })}</>;
}

function Status({ job }: { job: Job }) {
  const t = useT();
  if (job.status === "queued") return <QueuedStatus job={job} />;
  if (job.status === "running") {
    const pct = percent(job.progress, job.from, job.to);
    return <>{pct === null ? t("job_running") : t("job_running_pct", { pct })}</>;
  }
  if (job.status === "failed") return <span className="text-error">{t("job_failed")}</span>;
  if (job.status === "cancelled") return <>{t("job_cancelled")}</>;
  if (job.status === "done") return <>{t("job_done")}</>;
  return <span translate="no">{job.status}</span>;
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex min-w-0 flex-col gap-3 rounded-md border bg-surface p-4">
      <h2 className="text-sm font-semibold">{title}</h2>
      {children}
    </section>
  );
}

const GRID = "grid grid-cols-[minmax(8rem,max-content)_1fr] gap-x-6 gap-y-1.5 text-sm";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="contents">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

/** The progress line and, for `processed <YYYY-MM>`, the percentage and its bar (AC-37, AC-38). */
function Progress({ job }: { job: Job }) {
  const t = useT();
  const pct = percent(job.progress, job.from, job.to);
  const m = months(job.progress, job.from, job.to);
  return (
    <Card title={t("job_progress")}>
      {pct !== null && m !== null && (
        <>
          <p className="flex flex-wrap items-baseline gap-2">
            <span className="text-xl font-semibold tabular-nums">{pct}%</span>
            <span className="text-sm text-muted-foreground tabular-nums">
              {t("job_progress_months", { done: m.done, total: m.total })}
            </span>
          </p>
          <div
            role="progressbar"
            aria-label={t("job_progress")}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct}
            className="h-2 w-full overflow-hidden rounded-sm border bg-surface-2"
          >
            <div className="h-full bg-primary" style={{ width: `${pct}%` }} />
          </div>
        </>
      )}
      <p translate="no" className="font-mono text-xs break-words whitespace-pre-wrap">
        {job.progress === null ? (
          <span className="font-sans text-muted-foreground">{t("job_progress_none")}</span>
        ) : (
          escapeControls(job.progress)
        )}
      </p>
      <p className="text-xs text-muted-foreground">{t("job_progress_note")}</p>
    </Card>
  );
}

/** What was requested: strategy, edited fields, instrument, timeframes, period, datasets (AC-37,
 * AC-41). A job from a whole config has no base to compare with, so it names no fields. */
function Requested({ job }: { job: Job }) {
  const t = useT();
  const whole = job.rerun_of === null && !job.strategy.includes("/");
  const edited = editedKeys(job.overrides);
  const muted = (text: string) => <span className="text-muted-foreground">{text}</span>;
  return (
    <Card title={t("job_requested")}>
      <dl className={GRID}>
        <Row label={t("job_strategy")}>
          <code translate="no" className="font-mono text-xs">
            {job.strategy}
          </code>
        </Row>
        {job.rerun_of !== null && (
          <Row label={t("job_rerun_of")}>
            <Link
              to={`/runs/${encodeURIComponent(job.rerun_of)}`}
              translate="no"
              className="font-mono text-xs underline"
            >
              {job.rerun_of}
            </Link>
          </Row>
        )}
        <Row label={t("job_edited")}>
          {whole ? (
            muted(t("job_whole_config"))
          ) : edited.length > 0 ? (
            <span translate="no">{edited.join(", ")}</span>
          ) : (
            muted(t("job_edited_none"))
          )}
        </Row>
        <Row label={t("job_instrument")}>
          <span translate="no">
            {list(job.config.instruments)} · {list(job.config.timeframes)}
          </span>
        </Row>
        <Row label={t("job_period")}>
          <span className="tabular-nums">
            {job.from} – {job.to}
          </span>
        </Row>
        <Row label={t("job_datasets")}>
          {list(job.config.datasets) ? (
            <span translate="no">{list(job.config.datasets)}</span>
          ) : (
            muted(t("job_datasets_none"))
          )}
        </Row>
      </dl>
    </Card>
  );
}

function Timing({ job, zone }: { job: Job; zone: string }) {
  const t = useT();
  const at = (iso: string | null) =>
    iso === null ? (
      <span className="text-muted-foreground">{t("job_not_yet")}</span>
    ) : (
      <span className="tabular-nums">{formatLocal(isoSeconds(iso), zone)}</span>
    );
  return (
    <Card title={t("job_timing")}>
      <dl className={GRID}>
        <Row label={t("job_queued_at")}>{at(job.created_utc)}</Row>
        <Row label={t("job_started_at")}>{at(job.started_utc)}</Row>
        {!LIVE.includes(job.status) && (
          <Row label={t("job_finished_at")}>{at(job.finished_utc)}</Row>
        )}
      </dl>
    </Card>
  );
}

/** A failed or cancelled job's error; for `short_history`, the day the history starts and Run from
 * <day>, which sends the same request with `accept_short_history` true (AC-41, AC-42). */
function Ended({ job }: { job: Job }) {
  const t = useT();
  const navigate = useNavigate();
  const submit = useSubmitJob();
  // One key per page: pressing again after no answer starts no second job.
  const key = useRef(crypto.randomUUID());
  const failed = job.status === "failed";
  const day = job.error_code === "short_history" ? job.available_from : null;
  return (
    <div
      role={failed ? "alert" : undefined}
      className={`flex flex-col gap-1 rounded-sm px-3 py-2 text-sm ${failed ? "bg-error-bg text-error" : "border bg-surface-2"}`}
    >
      <p className="font-medium">
        {failed ? t("job_failed") : t("job_cancelled")}
        {job.error_code !== null && (
          <>
            {" · "}
            <code translate="no" className="font-mono text-xs">
              {job.error_code}
            </code>
          </>
        )}
      </p>
      {job.error !== null && (
        <p translate="no" className="break-words whitespace-pre-wrap">
          {escapeControls(job.error)}
        </p>
      )}
      {day !== null && (
        <div className="mt-1 flex flex-wrap items-center gap-3 text-foreground">
          <span>{t("job_short_history", { day })}</span>
          <Button
            disabled={submit.isPending}
            onClick={() =>
              submit.mutate(
                { body: resend(job) as JobRequest, key: key.current },
                { onSuccess: (next) => navigate(`/jobs/${encodeURIComponent(next.job_id)}`) },
              )
            }
          >
            {t("job_run_from", { day })}
          </Button>
          {submit.isError && <span className="text-error">{refusal(submit.error, t)}</span>}
        </div>
      )}
    </div>
  );
}

function View({ job }: { job: Job }) {
  const t = useT();
  const navigate = useNavigate();
  const zone = browserZone();
  const live = LIVE.includes(job.status);
  const ended = job.status === "failed" || job.status === "cancelled";
  const type = typeOf(job);
  const name = job.strategy.includes("/") ? job.strategy.slice(job.strategy.indexOf("/") + 1) : "";
  return (
    <main className="flex max-w-[1120px] flex-1 flex-col gap-4 p-5">
      <header className="flex flex-col gap-1">
        <nav aria-label={t("breadcrumb")} translate="no" className="text-xs text-muted-foreground">
          <Link to="/strategies" className="hover:underline">
            {t("nav_runs")}
          </Link>
          {" / "}
          <Link to={strategyLink(type)} className="hover:underline">
            {type}
          </Link>
          {name && (
            <>
              {" / "}
              <Link to={strategyLink(type, name)} className="hover:underline">
                {name}
              </Link>
            </>
          )}
        </nav>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <h1 translate="no" className="text-base font-semibold break-all">
            {job.strategy} · {list(job.config.instruments)}
          </h1>
          <span className="text-sm" data-testid="job-status">
            <Status job={job} />
          </span>
          <div className="ml-auto flex flex-wrap gap-2">
            {live && <Confirm job={job} kind="cancel" onDone={() => {}} />}
            {ended && (
              <Link
                to={`/launch?job=${encodeURIComponent(job.job_id)}`}
                className={buttonVariants({ variant: "outline" })}
              >
                {t("job_edit_again")}
              </Link>
            )}
            <SaveConfigDialog
              type={type}
              config={job.config}
              period={{ from: job.from, to: job.to }}
              jobId={live ? job.job_id : undefined}
              from={name || "-"}
            />
            {ended && <Confirm job={job} kind="remove" onDone={() => navigate("/strategies")} />}
          </div>
        </div>
        <p className="flex flex-wrap gap-x-4 text-xs text-muted-foreground">
          <span>
            {t("job_id")} <code className="font-mono text-foreground">{job.job_id}</code>
          </span>
          <span>
            {t("meta_requested", {
              requester: job.requester,
              created: formatLocal(isoSeconds(job.created_utc), zone),
            })}
          </span>
          <span>{t("times_in", { zone })}</span>
        </p>
      </header>
      {ended && <Ended job={job} />}
      {live && <Progress job={job} />}
      <div className="grid gap-4 lg:grid-cols-2">
        <Requested job={job} />
        <Timing job={job} zone={zone} />
      </div>
    </main>
  );
}

function Loaded({ jobId }: { jobId: string }) {
  const t = useT();
  const navigate = useNavigate();
  const job = useJob(jobId);
  const data = job.data;
  // A done job's page turns into its run's viewer, with no reload (AC-39).
  useEffect(() => {
    if (data?.status === "done" && data.run_id)
      navigate(`/runs/${encodeURIComponent(data.run_id)}`, {
        replace: true,
        state: { reused: data.reused },
      });
  }, [data, navigate]);
  if (job.error instanceof ApiError && job.error.status === 404)
    return (
      <main className="flex flex-col items-start gap-2 p-5">
        <p translate="no" role="alert" className="text-sm break-all">
          {job.error.detail ?? t("job_none", { id: jobId })}
        </p>
        <Link to="/strategies" className="text-sm underline">
          {t("job_back")}
        </Link>
      </main>
    );
  if (job.isError)
    return (
      <main className="flex flex-col items-start gap-2 p-5">
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 rounded-md bg-error-bg px-3 py-2 text-sm text-error"
        >
          <span className="break-words">
            {t("load_error", {
              what: t("what_job"),
              status:
                job.error instanceof ApiError && job.error.status !== null
                  ? String(job.error.status)
                  : t("no_answer"),
            })}
          </span>
          <Button variant="outline" size="sm" onClick={() => retry([job])}>
            {t("retry")}
          </Button>
        </div>
      </main>
    );
  if (!data || data.status === "done")
    return (
      <main className="p-5">
        <Loading />
      </main>
    );
  return <View job={data} />;
}

/** `/jobs/:jobId`: a job until it is done, then its run's viewer (B4-launcher AC-37–AC-42, 6.8);
 * only where the API allows writes (AC-46). */
export function JobPage() {
  const t = useT();
  const access = useAccess();
  const jobId = useParams().jobId ?? "";
  if (access.isPending)
    return (
      <main className="p-5">
        <Loading />
      </main>
    );
  if (access.data !== true) return <p className="p-6 text-sm">{t("jobs_tunnel_only")}</p>;
  return <Loaded key={jobId} jobId={jobId} />;
}
