import createClient from "openapi-fetch";
import type { paths } from "./schema";

/** The one way the UI reaches the backtester: its REST API, same origin (ARCH-4.7).
 * `fetch` is looked up on each call, so tests can stub it. */
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});
