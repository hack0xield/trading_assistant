// Push notifications on this device (`A3-push` AC-2–AC-7, AC-23). Outside the Save form: each
// press applies at once. The state is stated in words (spec 7.3).

import { Button } from "#components/ui/button";
import { ApiError, pushSupported, usePush, useTurnPushOff, useTurnPushOn } from "../../api/client";

const STATES = {
  on: "On",
  off: "Off",
  blocked: "Blocked in the browser",
  unsupported: "Not supported here",
  checking: "Checking…",
};

/** iPad on iPadOS names itself a Mac, but a Mac has no touch points. */
const isAppleTouch = () =>
  /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);

export function NotificationsRow() {
  const push = usePush();
  const turnOn = useTurnPushOn();
  const turnOff = useTurnPushOff();
  const state = !pushSupported()
    ? "unsupported"
    : push.isFetchedAfterMount
      ? // A failed read is not on (AC-7).
        push.isError
        ? "off"
        : (push.data?.state ?? "off")
      : "checking";
  const busy = turnOn.isPending || turnOff.isPending;
  const refused = turnOn.error instanceof ApiError && turnOn.error.status === 422;

  return (
    <section aria-labelledby="notifications-label" className="rounded-md border">
      <div className="grid items-center gap-x-6 gap-y-2 px-4 py-3.5 md:grid-cols-[280px_minmax(0,1fr)]">
        <div>
          <h3 id="notifications-label" className="text-[13px] font-medium">
            Notifications
          </h3>
          <p className="text-xs text-muted-foreground">
            Messages it sends first, on this device. Applies at once, without Save.
          </p>
        </div>
        <div className="flex flex-col items-start gap-1">
          <div className="flex items-center gap-3">
            <span aria-live="polite">{STATES[state]}</span>
            {(state === "on" || state === "off") && (
              <Button
                variant="outline"
                className="px-4 max-md:h-11"
                disabled={busy}
                onClick={() => {
                  turnOn.reset();
                  turnOff.reset();
                  if (state === "on") turnOff.mutate();
                  // Asked here: Safari asks only from the press itself.
                  else turnOn.mutate(Promise.resolve(Notification.requestPermission()));
                }}
              >
                {state === "on" ? "Turn off" : "Turn on"}
              </Button>
            )}
          </div>
          {state === "blocked" && (
            <p className="text-xs text-muted-foreground">
              Allow notifications for this site in your browser’s settings, then open Settings
              again.
            </p>
          )}
          {state === "unsupported" && isAppleTouch() && (
            <p className="text-xs text-muted-foreground">
              On iPhone and iPad, add this app to the Home Screen and turn notifications on there.
            </p>
          )}
          {(turnOn.isError || turnOff.isError) && (
            <p role="alert" className="text-xs text-error">
              ✕{" "}
              {refused
                ? "This browser’s push service is not supported."
                : `Could not turn notifications ${turnOff.isError ? "off" : "on"}. Try again.`}
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
