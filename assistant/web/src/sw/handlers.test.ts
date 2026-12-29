import { describe, expect, it } from "vitest";
import { mustShow, pushAction, tappedWindow } from "./handlers";

const DATA = { title: "EURUSD check", body: "The setup you asked about.", chat_id: "c1" };
const at = (visibilityState = "hidden", focused = false) => ({ visibilityState, focused });

describe("push", () => {
  it("pu_ac16_ a notification is tagged by its chat and carries the chat's path", () => {
    expect(pushAction(DATA, [], false)).toEqual({
      title: "EURUSD check",
      options: {
        body: "The setup you asked about.",
        tag: "c1",
        renotify: true,
        icon: "/icons/icon-192.png",
        data: { url: "/chats/c1" },
      },
    });
  });

  it("pu_ac18_ no notification while any window is visible", () => {
    expect(pushAction(DATA, [at(), at("visible")], false)).toBeNull();
    expect(pushAction(DATA, [at()], false)).not.toBeNull();
  });

  it("pu_ac18_ a browser that must show every push shows it with a window visible", () => {
    expect(pushAction(DATA, [at("visible")], true)).not.toBeNull();
  });

  it.each([
    ["https://web.push.apple.com/QGk", true],
    ["https://push.apple.com/QGk", true],
    ["https://evilpush.apple.com/QGk", false],
    ["https://fcm.googleapis.com/fcm/send/push.apple.com", false],
  ])("pu_ac18_ %s must show every push: %s", (endpoint, must) => {
    expect(mustShow(endpoint)).toBe(must);
  });
});

describe("notification click", () => {
  it("pu_ac15_ goes to the window in use, else one in sight, else any", () => {
    const [hidden, visible, focused] = [at(), at("visible"), at("visible", true)];
    expect(tappedWindow([hidden, visible, focused])).toBe(focused);
    expect(tappedWindow([hidden, visible])).toBe(visible);
    expect(tappedWindow([hidden])).toBe(hidden);
    expect(tappedWindow([])).toBeUndefined();
  });
});
