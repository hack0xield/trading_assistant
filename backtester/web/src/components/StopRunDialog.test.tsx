import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/queries";
import { I18nProvider, useLanguage } from "@/lib/i18n";
import { StopRunDialog } from "./StopRunDialog";

afterEach(() => localStorage.clear());

function Switch() {
  const [, set] = useLanguage();
  return (
    <button type="button" onClick={() => set("ru")}>
      ru
    </button>
  );
}

const show = (mode: "live" | "signal", stop = vi.fn().mockResolvedValue({}), onEnded = vi.fn()) => {
  render(
    <I18nProvider>
      <StopRunDialog strategy="eurusd_h1" mode={mode} stop={stop} onEnded={onEnded} />
    </I18nProvider>,
  );
  return { stop, onEnded };
};
const pressStop = () => userEvent.click(screen.getByRole("button", { name: "Stop…" }));

describe("StopRunDialog", () => {
  it("AC-27: a live run's dialog names the strategy and offers Cancel, Stop and Stop and close all", async () => {
    show("live");
    await pressStop();
    expect(screen.getByRole("heading", { name: "Stop the live run?" })).toBeInTheDocument();
    expect(screen.getByText(/eurusd_h1 places no new orders/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /^Stop Open positions stay on the demo account/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop and close all" })).toBeInTheDocument();
  });

  it("AC-27: a signal run's dialog has Cancel and Stop only", async () => {
    show("signal");
    await pressStop();
    expect(screen.getByRole("heading", { name: "Stop the signal run?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stop and close all" })).toBeNull();
  });

  it("AC-28: Cancel sends nothing", async () => {
    const { stop } = show("live");
    await pressStop();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(stop).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("AC-28: Stop keeps positions, Stop and close all does not; each sends one request", async () => {
    const { stop } = show("live");
    await pressStop();
    await userEvent.click(screen.getByRole("button", { name: /^Stop Open positions/ }));
    await waitFor(() => expect(stop).toHaveBeenCalledTimes(1));
    expect(stop).toHaveBeenLastCalledWith(true);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await pressStop();
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    await waitFor(() => expect(stop).toHaveBeenCalledTimes(2));
    expect(stop).toHaveBeenLastCalledWith(false);
  });

  it("AC-28: a signal run's Stop sends keep positions false", async () => {
    const { stop } = show("signal");
    await pressStop();
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(stop).toHaveBeenCalledWith(false));
  });

  it.each([
    ["no answer", new ApiError(null, null)],
    ["a 5xx answer", new ApiError(503, "terminal down")],
  ])("AC-34: %s keeps the dialog open with the failure line", async (_, error) => {
    const { stop } = show("live", vi.fn().mockRejectedValue(error));
    await pressStop();
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The run could not be stopped and is still running. You can try again.",
    );
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    await waitFor(() => expect(stop).toHaveBeenCalledTimes(2));
  });

  it("AC-35: a 409 closes the dialog and reports the run ended", async () => {
    const { onEnded } = show("live", vi.fn().mockRejectedValue(new ApiError(409, "not running")));
    await pressStop();
    await userEvent.click(screen.getByRole("button", { name: "Stop and close all" }));
    await waitFor(() => expect(onEnded).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("AC-46: the dialog reads in Russian by the language switch", async () => {
    render(
      <I18nProvider>
        <Switch />
        <StopRunDialog strategy="eurusd_h1" mode="live" stop={vi.fn()} />
      </I18nProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "ru" }));
    await userEvent.click(screen.getByRole("button", { name: "Остановить…" }));
    expect(screen.getByRole("heading", { name: "Остановить live-запуск?" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Остановить и закрыть всё" })).toBeInTheDocument();
  });
});
