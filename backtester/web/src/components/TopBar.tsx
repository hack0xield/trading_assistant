import { Moon, Sun } from "lucide-react";
import { NavLink } from "react-router";
import { useAccess } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { type Language, useLanguage, useT } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";

const NAV = [
  { to: "/strategies", label: "nav_runs", write: false },
  { to: "/launch", label: "nav_launch", write: true },
  { to: "/data", label: "nav_data", write: false },
] as const;

const LANGUAGES: Language[] = ["en", "ru"];

/** On every page: the name, the Runs link, the language switch and the theme toggle (AC-16). */
export function TopBar() {
  const t = useT();
  const [lang, setLang] = useLanguage();
  const [theme, toggleTheme] = useTheme();
  // Launch only where the API allows writes: never on the public proxy (B4-launcher AC-46).
  const writes = useAccess().data === true;
  return (
    <header className="flex h-11 items-center gap-3 border-b bg-surface px-3 sm:gap-6 sm:px-4">
      {/* Hidden on phones, so the admin's bar with Launch fits 360 px (B2-data-view 3.4). */}
      <span className="hidden font-mono text-sm sm:inline">backtester</span>
      <nav className="flex h-full flex-1 items-stretch gap-3 text-sm sm:gap-4">
        {NAV.filter((n) => writes || !n.write).map(({ to, label }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `flex items-center border-b-2 px-1 ${isActive ? "border-primary text-foreground" : "border-transparent text-muted-foreground"}`
            }
          >
            {t(label)}
          </NavLink>
        ))}
      </nav>
      <fieldset
        aria-label={t("top_bar_language")}
        className="m-0 flex items-center gap-1 border-0 p-0 text-xs"
      >
        {LANGUAGES.map((l, i) => (
          <span key={l} className="flex items-center gap-1">
            {i > 0 && <span aria-hidden="true">·</span>}
            <button
              type="button"
              lang={l}
              aria-pressed={lang === l}
              onClick={() => setLang(l)}
              className={`rounded-sm px-1 py-0.5 ${lang === l ? "font-semibold text-foreground" : "text-muted-foreground"}`}
            >
              {l.toUpperCase()}
            </button>
          </span>
        ))}
      </fieldset>
      <Button variant="ghost" size="icon" aria-label={t("top_bar_theme")} onClick={toggleTheme}>
        {theme === "dark" ? <Sun /> : <Moon />}
      </Button>
    </header>
  );
}
