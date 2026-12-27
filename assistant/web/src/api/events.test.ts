import { expect, test } from "vitest";
import { createQueryClient, keys } from "./client";
import { applyEvent } from "./events";
import type { Mark, OpenChat } from "./types";

const mark: Mark = { id: "m1", reply_id: "r", jobs: 6, state: "waiting" };
const chat: OpenChat = { id: "b", title: "Gold", messages: [], marks: [] };

test("aa_ac26_ aa_ac27_ a mark event adds the mark to the open chat, then replaces it", () => {
  const client = createQueryClient();
  client.setQueryData<OpenChat>(keys.chat("b"), chat);
  const marks = () => client.getQueryData<OpenChat>(keys.chat("b"))?.marks;

  applyEvent(client, { type: "mark", chat_id: "b", mark });
  applyEvent(client, { type: "mark", chat_id: "b", mark: { ...mark, id: "m2" } });
  applyEvent(client, { type: "mark", chat_id: "b", mark: { ...mark, state: "cancelled" } });

  expect(marks()).toEqual([
    { ...mark, state: "cancelled" },
    { ...mark, id: "m2" },
  ]);
});

test("aa_ac26_ a mark event of a chat that was not read is left to the read", () => {
  const client = createQueryClient();

  applyEvent(client, { type: "mark", chat_id: "b", mark });

  expect(client.getQueryData(keys.chat("b"))).toBeUndefined();
});
