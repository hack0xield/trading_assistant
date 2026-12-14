import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { components } from "./schema";

export type RunStream = components["schemas"]["RunStreamOut"];
export type Connection = "live" | "reconnecting" | "ended" | "off";

/** A closed or failed stream opens again after this long. */
export const RETRY_MS = 3000;
/** The longest time without a message or a ping before the page reads the server as gone
 * (AC-11); the server pings after 5 s with nothing sent. */
export const SILENCE_MS = 10_000;

type Held = {
  runId: string;
  state: RunStream | null;
  version: number;
  updatedAt: Date | null;
  connection: Connection;
};

const empty = (runId: string): Held => ({
  runId,
  state: null,
  version: 0,
  updatedAt: null,
  connection: "live",
});

/** Whether the browser tab is shown; the stream is closed while it is hidden (AC-7). */
function useTabVisible(): boolean {
  const [visible, setVisible] = useState(document.visibilityState !== "hidden");
  useEffect(() => {
    const update = () => setVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);
  return visible;
}

/** The update stream of a running live or signal run (D-1). `on` is true only for such a run
 * (AC-8). One `EventSource` per open run, closed on unmount and while the tab is hidden. The first
 * message of each connection, a message that differs from the one before it, and the one that ends
 * the run each grow `version` and make the run's queries load again. The first message reloads even
 * on the page's first connection: the run's queries may come from the cache of an earlier visit, or
 * the run may have written after they loaded, so only a reload shows the folder's current data
 * (AC-1, AC-12).
 *
 * The connection reads `reconnecting` on the stream's error, or after `SILENCE_MS` without a message
 * or a `ping` event, which a connection that dropped without an error never sends (AC-11). */
export function useRunStream(
  runId: string,
  on: boolean,
): {
  state: RunStream | null;
  version: number;
  updatedAt: Date | null;
  connection: Connection;
} {
  const client = useQueryClient();
  const visible = useTabVisible();
  const [held, setHeld] = useState<Held>(() => empty(runId));

  useEffect(() => {
    if (!on || !visible) return;
    let source: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let quiet: ReturnType<typeof setTimeout> | undefined;

    const open = () => {
      const next = new EventSource(`/api/v1/runs/${runId}/stream`);
      source = next;
      // The last message of this connection; null until its first, which always reloads.
      let raw: string | null = null;
      const lost = () => {
        clearTimeout(quiet);
        next.close();
        source = null;
        setHeld((old) => ({
          ...(old.runId === runId ? old : empty(runId)),
          connection: "reconnecting",
        }));
        timer = setTimeout(open, RETRY_MS);
      };
      const heard = () => {
        clearTimeout(quiet);
        quiet = setTimeout(lost, SILENCE_MS);
      };
      heard();
      next.addEventListener("ping", heard);
      next.onmessage = (e: MessageEvent<string>) => {
        heard();
        let message: RunStream;
        try {
          message = JSON.parse(e.data) as RunStream;
        } catch {
          return;
        }
        const ended = message.status !== "running";
        const bump = e.data !== raw || ended;
        raw = e.data;
        const at = new Date();
        setHeld((old) => ({
          runId,
          state: message,
          version: old.runId === runId ? old.version + (bump ? 1 : 0) : bump ? 1 : 0,
          updatedAt: bump ? at : old.runId === runId ? old.updatedAt : null,
          connection: ended ? "ended" : "live",
        }));
        if (bump) {
          for (const key of ["run", "trades", "orders", "equity"]) {
            void client.invalidateQueries({ queryKey: [key, runId] });
          }
        }
        if (ended) {
          clearTimeout(quiet);
          next.close();
          source = null;
        }
      };
      next.onerror = lost;
    };
    open();
    return () => {
      clearTimeout(timer);
      clearTimeout(quiet);
      source?.close();
    };
  }, [runId, on, visible, client]);

  const mine = held.runId === runId ? held : empty(runId);
  return {
    state: mine.state,
    version: mine.version,
    updatedAt: mine.updatedAt,
    connection: on ? mine.connection : "off",
  };
}
