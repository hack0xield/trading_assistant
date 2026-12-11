import { Moon, Sun } from "lucide-react";
import { NavLink } from "react-router";
import { Button } from "@/components/ui/button";
import { type Language, useLanguage, useT } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";

const LANGUAGES: Language[] = ["en", "ru"];

/** On every page: the name, the Runs link, the language switch and the theme toggle (AC-16). */
export function TopBar() {
  const t = useT();
  const [lang, setLang] = useLanguage();
  const [theme, toggleTheme] = useTheme();
  return (
    <header className="flex h-11 items-center gap-6 border-b bg-surface px-4">
      <span className="font-mono text-sm">backtester</span>
      <nav className="flex h-full flex-1 items-stretch gap-4 text-sm">
        <NavLink
          to="/strategies"
          className={({ isActive }) =>
            `flex items-center border-b-2 px-1 ${isActive ? "border-primary text-foreground" : "border-transparent text-muted-foreground"}`
          }
        >
          {t("nav_runs")}
        </NavLink>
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
