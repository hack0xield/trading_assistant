// The chat API's shapes, written by hand: the service serves no OpenAPI schema, and the API is
// not contract (plan 1.9). Times are ISO 8601 with `Z`.

export type Me = { trader_id: string };

/** `GET` and `PUT /api/profile`; no instructions are `""`. */
export type Profile = {
  language: "en" | "ru";
  tone: "soft" | "strict";
  detail: "short" | "detailed";
  time_zone: string;
  instructions: string;
};

/** A row of `GET /api/time-zones`: the zone and today's offset, `+02:00`. */
export type TimeZone = { name: string; offset: string };

/** A model of the menu; no effort levels on OpenRouter. */
export type OfferedModel = { id: string; name: string; efforts: string[] };

export type ModelChoice = { model: string; effort: string | null };

/** `GET /api/models`: the menu, and the trader's choice as the next message will use it. */
export type Models = {
  models: OfferedModel[];
  default_model: string;
  default_effort: string | null;
  choice: ModelChoice;
};

export type Chat = {
  id: string;
  title: string;
  updated_at: string;
  unread: boolean;
  /** A reply is being written in it. */
  writing: boolean;
};

/** A `backtester` job answer as the service read it; only the fields a result card shows. */
export type CardJob = {
  job_id: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  run_id?: string | null;
  strategy?: string;
  overrides?: Record<string, unknown> | null;
  config?: { instruments?: string[]; timeframes?: string[] };
  from?: string;
  to?: string;
  progress?: string | null;
  error?: string | null;
  error_code?: string | null;
  link?: string | null;
  reused?: boolean;
  created_utc?: string;
  finished_utc?: string | null;
};

/** A `backtester` run summary; only the fields a result card shows. */
export type RunSummary = {
  run_id: string;
  link?: string | null;
  type?: string;
  /** The strategy's name; `-` for a run stored without one. */
  strategy?: string;
  symbol?: string;
  timeframes?: string[];
  from?: string;
  to?: string;
  tier?: "untested" | "rare" | "popular";
  created_utc?: string;
  metrics?: {
    net_usd?: number | null;
    trades?: number | null;
    /** A fraction: 0.413 is 41.3%. */
    win_rate?: number | null;
    profit_factor?: number | null;
    avg_r?: number | null;
    /** A drawdown, as a positive number. */
    max_drawdown_pct?: number | null;
    max_drawdown_usd?: number | null;
  };
  warnings?: number;
};

/** A backtest's result card (`A1-backtests-in-chat` AC-12–AC-19). */
export type CardPart = {
  type: "card";
  /** The job ID, or the run ID of a card with no job. */
  key: string;
  job: CardJob | null;
  summary: RunSummary | null;
  summary_error: { reason: string; status: number | null } | null;
  /** When the service read the job answer. */
  read_at: string | null;
};

export type Part =
  | CardPart
  | { type: "text"; text: string }
  | { type: "thinking"; text: string }
  | {
      type: "tool";
      id: string;
      name: string;
      status: "running" | "done" | "failed";
      args: unknown;
      result: unknown;
    };

export type MessageStatus =
  | "writing"
  | "complete"
  | "stopped"
  | "cut_off"
  | "failed"
  | "interrupted"
  | "refused"
  | "limit"
  | "too_long";

export type Message = {
  id: string;
  chat_id: string;
  role: "user" | "assistant" | "notice";
  parts: Part[];
  status: MessageStatus;
  created_at: string;
  /** The tool rounds of a reply that ended at their limit, else `null`. */
  rounds?: number | null;
};

/** `GET /api/chats/{chat_id}`. */
export type OpenChat = { id: string; title: string; messages: Message[] };

/** A frame of `/api/events`. */
export type TraderEvent =
  | { type: "chat"; chat: Chat }
  | { type: "message"; chat_id: string; message: Message };
