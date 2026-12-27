// One run of the model's code: a tool-call row that opens to the code, the calls it made to our
// tools and its output (`A1-autonomous-analysis` AC-4–AC-6; artboard CodeRunStates). The code,
// its output and errors are untrusted and show as text only (spec 9.1, 9.2).

import type { CodeCall, CodePart } from "../../api/types";
import { Row } from "./parts";

const STATES = {
  running: ["◌", "running"],
  done: ["✓", "finished"],
  failed: ["✕", "failed"],
} as const;

/** The provider's other two code tools run a shell command and a file operation. */
const LANGUAGES: Record<string, string> = {
  bash_code_execution: "Bash",
  text_editor_code_execution: "File",
};

/** JSON on one line with spaces, `{ "run_id": "a" }`; a string is shown as it is. */
const inline = (value: unknown) =>
  typeof value === "string" ? value : (JSON.stringify(value, null, 1) ?? "").replace(/\n\s*/g, " ");

const LABEL = "type-label text-muted-foreground";
const BLOCK = "max-h-60 overflow-auto rounded-md px-2.5 py-2 type-mono leading-normal";

function Call({ call }: { call: CodeCall }) {
  const [glyph, word] = STATES[call.status];
  const tone = call.status === "failed" ? "text-error" : undefined;
  const args = inline(call.args);
  return (
    <li className="flex min-h-6 flex-wrap items-center gap-x-2 py-0.5">
      <span aria-hidden="true" className={tone}>
        {glyph}
      </span>
      <span translate="no" className="type-mono wrap-anywhere text-foreground">
        {call.name}
      </span>
      {/* Under the name on phones. */}
      <span
        translate="no"
        title={args}
        className="min-w-0 flex-1 truncate type-mono max-md:order-1 max-md:basis-full"
      >
        {args}
      </span>
      <span className={tone}>{word}</span>
      {call.status === "failed" && (
        <span className="order-2 basis-full pb-0.5 pl-4.5 type-mono text-error wrap-anywhere">
          {inline(call.result)}
        </span>
      )}
    </li>
  );
}

export function CodeRun({ run }: { run: CodePart }) {
  const [glyph, word] = STATES[run.status];
  const tone = run.status === "failed" ? "text-error" : undefined;
  const count = run.calls.length;
  const failed = run.calls.filter((call) => call.status === "failed").length;
  return (
    <Row
      summary={
        <>
          <span aria-hidden="true" className={tone}>
            {glyph}
          </span>{" "}
          <span translate="no" className="shrink-0 type-mono text-foreground max-md:text-[13px]">
            {run.name}
          </span>{" "}
          <span className={tone}>{word}</span>{" "}
          {/* Wraps on a narrow screen rather than cut off the failed count (AC-4). */}
          <span className="min-w-0 leading-tight">
            · {count} {count === 1 ? "call" : "calls"} to our tools
            {failed > 0 && `, ${failed} failed`}
          </span>
        </>
      }
    >
      <div className="ml-5 flex min-w-0 flex-col gap-2 pt-1 pb-2">
        <span className={LABEL}>Code · {LANGUAGES[run.name] ?? "Python"}</span>
        <pre translate="no" className={`${BLOCK} bg-surface-2`}>
          {run.code}
        </pre>
        {count > 0 && (
          <>
            <span className={LABEL}>Calls to our tools · {count}</span>
            <ul className="max-h-60 overflow-auto rounded-md bg-surface-2 px-2.5 py-1 text-xs text-muted-foreground max-md:text-[13px]">
              {run.calls.map((call) => (
                <Call key={call.id} call={call} />
              ))}
            </ul>
          </>
        )}
        {run.output !== null && (run.output !== "" || run.error === null) && (
          <>
            <span className={LABEL}>Output</span>
            <pre className={`${BLOCK} bg-surface-2`}>{run.output}</pre>
          </>
        )}
        {run.error !== null && (
          <>
            <span className="type-label text-error">
              <span aria-hidden="true">✕</span> Error
            </span>
            <pre className={`${BLOCK} bg-error-bg whitespace-pre-wrap wrap-anywhere text-error`}>
              {run.error}
            </pre>
          </>
        )}
      </div>
    </Row>
  );
}
