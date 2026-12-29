import "@testing-library/jest-dom/vitest";
import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../../api/client";
import { NotificationsRow } from "./NotificationsRow";

/** Base64url of the bytes 1, 2, 3, the service's key here. */
const KEY = "AQID";
const ENDPOINT = "https://fcm.googleapis.com/fcm/send/one";
const KEYS = { p256dh: "point", auth: "secret" };

function subscription(endpoint: string, key: number[]) {
  return {
    endpoint,
    options: { applicationServerKey: new Uint8Array(key).buffer },
    toJSON: () => ({ endpoint, expirationTime: null, keys: KEYS }),
    unsubscribe: vi.fn(async () => true),
  };
}
type Subscription = ReturnType<typeof subscription>;

type Setup = {
  permission?: NotificationPermission;
  /** What the permission prompt answers. */
  answer?: NotificationPermission;
  /** The key of the subscription the browser already has. */
  subscribed?: number[];
  /** The service holds that subscription for this trader. */
  held?: boolean;
  /** The service refuses a subscription. */
  refuses?: boolean;
  /** The service answers 500 to requests of this method on a path ending so. */
  fails?: [method: string, path: string];
  /** No worker is ever ready, as under `npm run dev`. */
  noWorker?: boolean;
};

function setUp(setup: Setup = {}) {
  let current: Subscription | null = setup.subscribed
    ? subscription(ENDPOINT, setup.subscribed)
    : null;
  let held = setup.held ?? false;
  const old = current;
  const subscribe = vi.fn(async (options: PushSubscriptionOptionsInit) => {
    const made = subscription(
      "https://fcm.googleapis.com/fcm/send/new",
      Array.from(options.applicationServerKey as Uint8Array),
    );
    made.unsubscribe.mockImplementation(async () => {
      current = null;
      return true;
    });
    current = made;
    return made;
  });
  old?.unsubscribe.mockImplementation(async () => {
    current = null;
    return true;
  });
  const registration = {
    pushManager: { getSubscription: vi.fn(async () => current), subscribe },
  };
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {
      ready: setup.noWorker ? new Promise(() => {}) : Promise.resolve(registration),
      getRegistration: async () => (setup.noWorker ? undefined : registration),
    },
  });
  vi.stubGlobal("PushManager", class {});
  const notification = {
    permission: setup.permission ?? "default",
    requestPermission: vi.fn(async () => {
      notification.permission = setup.answer ?? "granted";
      return notification.permission;
    }),
  };
  vi.stubGlobal("Notification", notification);

  const calls: [string, string, unknown][] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      const body = init?.body === undefined ? undefined : JSON.parse(String(init.body));
      calls.push([method, path, body]);
      if (setup.fails?.[0] === method && path.endsWith(setup.fails[1])) {
        return new Response("", { status: 500 });
      }
      if (path === "/api/push/key") return Response.json({ public_key: KEY });
      if (path === "/api/push/subscription/state") return Response.json({ on: held });
      if (method === "PUT" && setup.refuses) {
        return Response.json({ code: "push_unsupported" }, { status: 422 });
      }
      held = method === "PUT";
      return new Response(null, { status: 204 });
    }),
  );
  /** From here on the browser never answers for its subscription. */
  const silence = () =>
    registration.pushManager.getSubscription.mockReturnValue(new Promise(() => {}));
  return { calls, subscribe, old, current: () => current, silence };
}

function show() {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <NotificationsRow />
    </QueryClientProvider>,
  );
}

const button = (name: string) => screen.findByRole("button", { name });
const sent = (calls: [string, string, unknown][], method: string) =>
  calls.filter(([m, path]) => m === method && path === "/api/push/subscription");

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  Reflect.deleteProperty(navigator, "serviceWorker");
});

test("pu_ac2_ pu_ac7_ shows on only for a subscription the service holds under its key", async () => {
  const { calls } = setUp({ permission: "granted", subscribed: [1, 2, 3], held: true });
  show();

  expect(screen.getByRole("heading", { name: "Notifications" })).toBeInTheDocument();
  expect(await screen.findByText("On")).toBeInTheDocument();
  expect(await button("Turn off")).toBeInTheDocument();
  expect(calls).toContainEqual(["POST", "/api/push/subscription/state", { endpoint: ENDPOINT }]);
});

test.each([
  ["no subscription", {}],
  ["one the service does not hold", { subscribed: [1, 2, 3] }],
  ["one made under another key", { subscribed: [9, 9, 9], held: true }],
])("pu_ac7_ shows off for %s", async (_, setup: Setup) => {
  setUp({ permission: "granted", ...setup });
  show();

  expect(await button("Turn on")).toBeInTheDocument();
  expect(screen.getByText("Off")).toBeInTheDocument();
});

test("pu_ac7_ shows off, not a wait without end, when no worker is ever ready", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  setUp({ noWorker: true });
  show();

  await vi.advanceTimersByTimeAsync(5000);

  expect(await button("Turn on")).toBeInTheDocument();
  fireEvent.click(await button("Turn on"));
  await vi.advanceTimersByTimeAsync(5000);
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not turn notifications on");
});

test("pu_ac7_ shows off when the service cannot say whether it holds the subscription", async () => {
  setUp({
    permission: "granted",
    subscribed: [1, 2, 3],
    held: true,
    fails: ["POST", "/state"],
  });
  show();

  expect(await button("Turn on")).toBeInTheDocument();
  expect(screen.getByText("Off")).toBeInTheDocument();
});

test("pu_ac3_ pu_ac9_ Turn on subscribes under the service's key and stores it at once", async () => {
  const { calls, subscribe, old } = setUp({ subscribed: [9, 9, 9] });
  show();

  fireEvent.click(await button("Turn on"));

  expect(await button("Turn off")).toBeInTheDocument();
  expect(screen.getByText("On")).toBeInTheDocument();
  expect(old?.unsubscribe).toHaveBeenCalled();
  expect(subscribe).toHaveBeenCalledWith({
    userVisibleOnly: true,
    applicationServerKey: new Uint8Array([1, 2, 3]),
  });
  expect(sent(calls, "PUT")).toEqual([
    [
      "PUT",
      "/api/push/subscription",
      { endpoint: "https://fcm.googleapis.com/fcm/send/new", keys: KEYS },
    ],
  ]);
});

test("pu_ac4_ shows blocked with the how-to line when permission is refused", async () => {
  const { calls, subscribe } = setUp({ answer: "denied" });
  show();

  fireEvent.click(await button("Turn on"));

  expect(await screen.findByText("Blocked in the browser")).toBeInTheDocument();
  expect(screen.getByText(/Allow notifications for this site/)).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  expect(subscribe).not.toHaveBeenCalled();
  expect(sent(calls, "PUT")).toEqual([]);
});

test("pu_ac4_ stays off, with no error, when the permission prompt is dismissed", async () => {
  const { calls, subscribe } = setUp({ answer: "default" });
  show();

  fireEvent.click(await button("Turn on"));
  await waitFor(() => expect(Notification.requestPermission).toHaveBeenCalledOnce());

  await waitFor(() => expect(screen.getByRole("button", { name: "Turn on" })).toBeEnabled());
  expect(screen.getByText("Off")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(subscribe).not.toHaveBeenCalled();
  expect(sent(calls, "PUT")).toEqual([]);
});

test("pu_ac4_ shows blocked on opening when the browser already refuses", async () => {
  setUp({ permission: "denied" });
  show();

  expect(await screen.findByText("Blocked in the browser")).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

test("pu_ac5_ shows not supported, with no control, without Web Push", async () => {
  show();

  expect(screen.getByText("Not supported here")).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  expect(screen.queryByText(/Home Screen/)).not.toBeInTheDocument();
});

test.each([
  ["iPhone", "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", 5],
  ["iPad with a desktop agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)", 5],
])("pu_ac5_ says to add the app to the Home Screen on %s", (_, agent, touches) => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(agent);
  Object.defineProperty(navigator, "maxTouchPoints", { configurable: true, value: touches });
  show();

  expect(screen.getByText("Not supported here")).toBeInTheDocument();
  expect(screen.getByText(/add this app to the Home Screen/)).toBeInTheDocument();
  Reflect.deleteProperty(navigator, "maxTouchPoints");
});

test("pu_ac6_ Turn off deletes the subscription and unsubscribes the browser", async () => {
  const { calls, old, current } = setUp({
    permission: "granted",
    subscribed: [1, 2, 3],
    held: true,
  });
  show();

  fireEvent.click(await button("Turn off"));

  expect(await button("Turn on")).toBeInTheDocument();
  expect(screen.getByText("Off")).toBeInTheDocument();
  expect(sent(calls, "DELETE")).toEqual([
    ["DELETE", "/api/push/subscription", { endpoint: ENDPOINT }],
  ]);
  expect(old?.unsubscribe).toHaveBeenCalled();
  expect(current()).toBeNull();
});

test("pu_ac6_ stays on and says so when the service does not delete the subscription", async () => {
  const { old, current } = setUp({
    permission: "granted",
    subscribed: [1, 2, 3],
    held: true,
    fails: ["DELETE", "/subscription"],
  });
  show();

  fireEvent.click(await button("Turn off"));

  expect(await screen.findByRole("alert")).toHaveTextContent("Could not turn notifications off");
  expect(screen.getByText("On")).toBeInTheDocument();
  expect(old?.unsubscribe).not.toHaveBeenCalled();
  expect(current()).toBe(old);
});

test("pu_ac6_ says so when the browser never answers for its subscription", async () => {
  const { calls, silence } = setUp({ permission: "granted", subscribed: [1, 2, 3], held: true });
  show();
  const turnOff = await button("Turn off");
  vi.useFakeTimers({ shouldAdvanceTime: true });
  silence();

  fireEvent.click(turnOff);
  await vi.advanceTimersByTimeAsync(5000);

  expect(await screen.findByRole("alert")).toHaveTextContent("Could not turn notifications off");
  expect(screen.getByText("On")).toBeInTheDocument();
  expect(await button("Turn off")).toBeEnabled();
  expect(sent(calls, "DELETE")).toEqual([]);
});

test("pu_ac23_ stays off and says the push service is not supported", async () => {
  const { current } = setUp({ refuses: true });
  show();

  fireEvent.click(await button("Turn on"));

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "This browser’s push service is not supported.",
  );
  expect(screen.getByText("Off")).toBeInTheDocument();
  expect(current()).toBeNull();
});
