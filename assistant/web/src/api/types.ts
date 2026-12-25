// The chat API's shapes, written by hand: the service serves no OpenAPI schema, and the API is
// not contract (plan 1.9). Times are ISO 8601 with `Z`.

export type Me = { trader_id: string };

export type Chat = {
  id: string;
  title: string;
  updated_at: string;
  unread: boolean;
  /** A reply is being written in it. */
  writing: boolean;
};

export type Part =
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
};

/** `GET /api/chats/{chat_id}`. */
export type OpenChat = { id: string; title: string; messages: Message[] };

/** A frame of `/api/events`. */
export type TraderEvent =
  | { type: "chat"; chat: Chat }
  | { type: "message"; chat_id: string; message: Message };
