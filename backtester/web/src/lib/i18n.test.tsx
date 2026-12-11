import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { en, I18nProvider, pickLanguage, ru, useLanguage, useT } from "./i18n";

afterEach(() => localStorage.clear());

// B2-run-viewer AC-17, 6.12
describe("pickLanguage", () => {
  it.each([
    ["?lang=ru", "en", ["en-US"], "ru"],
    ["?lang=en", "ru", ["ru"], "en"],
    ["", "ru", ["en-US"], "ru"],
    ["", null, ["ru-RU", "en"], "ru"],
    ["", null, ["en-US", "ru"], "en"],
    ["", null, [], "en"],
    ["?lang=de", "ru", ["en"], "ru"],
    ["?lang=de", null, ["ru"], "ru"],
    ["", "de", ["en"], "en"],
  ] as const)("search %s saved %s languages %s gives %s", (search, saved, languages, expected) => {
    expect(pickLanguage(search, saved, languages)).toBe(expected);
  });
});

// B2-run-viewer AC-20: a Russian dictionary missing a key does not compile (`tsc` in `npm run check`)
describe("dictionaries", () => {
  it("rejects a Russian dictionary that lacks a key", () => {
    // @ts-expect-error `nav_runs` is missing
    const incomplete: Record<keyof typeof en, string> = { ...ru, nav_runs: undefined };
    expect(incomplete).toBeDefined();
  });

  it("has the same keys in both languages", () => {
    expect(Object.keys(ru).sort()).toEqual(Object.keys(en).sort());
  });
});

function Probe() {
  const t = useT();
  const [, setLang] = useLanguage();
  return (
    <>
      <p>{t("version_runs", { version: 2, runs: 61 })}</p>
      <button type="button" onClick={() => setLang("ru")}>
        to ru
      </button>
    </>
  );
}

// B2-run-viewer AC-18, AC-19
describe("I18nProvider", () => {
  it("switches the texts without a reload, keeps the numbers and saves the choice", async () => {
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByText("v2 · 61 runs")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "to ru" }));
    expect(screen.getByText("v2 · запусков: 61")).toBeInTheDocument();
    expect(localStorage.getItem("bt.lang")).toBe("ru");
  });
});
