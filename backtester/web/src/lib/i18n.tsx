import { createContext, type ReactNode, useCallback, useContext, useMemo, useState } from "react";

// Interface texts only; names, numbers, times and API texts are shown as they come (AC-19).
// `{name}` marks a value filled in by `t(key, { name })`.
export const en = {
  nav_runs: "Runs",
  top_bar_language: "Language",
  top_bar_theme: "Switch theme",
  not_found: "Page not found.",
  strategy_types: "Strategy types",
  types_and_strategies: "{types} types · {strategies} strategies",
  filter_strategies: "Filter strategies",
  version_runs: "v{version} · {runs} runs",
  tier_untested: "untested",
  tier_rare: "rare · {n}",
  tier_popular: "popular · {n}",
  all_runs: "All runs",
  history: "History",
  col_created: "Created",
  col_strategy: "Strategy",
  col_symbol_tf: "Symbol · TF",
  col_period: "Period",
  col_requester: "Requester",
  col_trades: "Trades",
  col_net: "Net, USD",
  col_run: "Run",
  times_in: "Times in {zone}",
  no_runs_title: "No runs yet",
  no_runs_hint: "bt run prints a link to each new run.",
  page_range: "{from}–{to} of {total} · newest first · click a row to open its run",
  previous_page: "Previous page",
  next_page: "Next page",
  loading: "Loading",
  retry: "Retry",
  load_error: "Could not load {what}: {status}",
  no_answer: "no answer",
  what_strategies: "strategies",
  what_runs: "runs",
  what_run: "run",
  what_chart: "chart",
  what_trades: "trades",
  status_completed: "✓ Completed",
  server_word: "server",
  meta_backtest: "Backtest · {timeframe}",
  meta_run: "Run",
  meta_requested: "Requested by {requester} · {created}",
  breadcrumb: "Breadcrumb",
  not_found_title: "No run with this ID",
  not_found_link_to: "Link to run",
  not_a_run_id:
    "This is not a run ID: a run link ends with 26 letters and digits. It may be cut off.",
  no_such_run: "No run has this ID on this server.",
  open_runs: "Open Runs",
  no_chart: "This run was stored before charts; run it again to chart it.",
  no_trades: "No trades in this run.",
  chart_label: "Price chart with trades and recorded lines",
  chart_previous_trade: "Previous trade",
  chart_next_trade: "Next trade",
  chart_zoom_out: "Zoom out",
  chart_zoom_in: "Zoom in",
  chart_whole_run: "Whole run",
  chart_controls: "Chart view",
  chart_zoom_factor: "Zoom {f}×",
  chart_price_auto: "Price auto",
  chart_price_factor: "Price {f}×",
  chart_auto: "Auto",
  chart_auto_label: "Auto price scale",
  tooltip_final: "final",
  legend: "Legend",
  legend_trades: "Trades",
  legend_panes: "Panes",
  legend_buy: "Buy entries",
  legend_short: "Short entries",
  legend_exit: "Exits",
  legend_sltp: "Stop loss, take profit",
  legend_orders: "Pending orders",
  legend_equity: "Equity",
  legend_drawdown: "Drawdown",
  has_final: "has final",
  show_all: "Show all",
  hide_all: "Hide all",
  done: "Done",
  legend_used: "value the strategy used",
  legend_final: "final value, where it differed; pending orders",
  pane_equity: "Equity, USD",
  pane_drawdown: "Drawdown, USD",
  no_equity: "No equity curve stored for this run.",
  what_orders: "orders",
  what_equity: "equity",
} as const;

export type Key = keyof typeof en;

export const ru: Record<Key, string> = {
  nav_runs: "Запуски",
  top_bar_language: "Язык",
  top_bar_theme: "Сменить тему",
  not_found: "Страница не найдена.",
  strategy_types: "Типы стратегий",
  types_and_strategies: "{types} типов · {strategies} стратегий",
  filter_strategies: "Фильтр стратегий",
  version_runs: "v{version} · запусков: {runs}",
  tier_untested: "не тестировалась",
  tier_rare: "редкая · {n}",
  tier_popular: "частая · {n}",
  all_runs: "Все запуски",
  history: "История",
  col_created: "Создан",
  col_strategy: "Стратегия",
  col_symbol_tf: "Символ · ТФ",
  col_period: "Период",
  col_requester: "Заказчик",
  col_trades: "Сделки",
  col_net: "Итог, USD",
  col_run: "Запуск",
  times_in: "Время: {zone}",
  no_runs_title: "Запусков пока нет",
  no_runs_hint: "bt run печатает ссылку на каждый новый запуск.",
  page_range: "{from}–{to} из {total} · сначала новые · нажмите на строку, чтобы открыть запуск",
  previous_page: "Предыдущая страница",
  next_page: "Следующая страница",
  loading: "Загрузка",
  retry: "Повторить",
  load_error: "Не удалось загрузить {what}: {status}",
  no_answer: "нет ответа",
  what_strategies: "стратегии",
  what_runs: "запуски",
  what_run: "запуск",
  what_chart: "график",
  what_trades: "сделки",
  status_completed: "✓ Завершён",
  server_word: "сервер",
  meta_backtest: "Бэктест · {timeframe}",
  meta_run: "Запуск",
  meta_requested: "Заказал: {requester} · {created}",
  breadcrumb: "Навигация",
  not_found_title: "Запуск с таким ID не найден",
  not_found_link_to: "Ссылка на запуск",
  not_a_run_id:
    "Это не ID запуска: ссылка на запуск заканчивается 26 буквами и цифрами. Возможно, она обрезана.",
  no_such_run: "На этом сервере нет запуска с таким ID.",
  open_runs: "Открыть запуски",
  no_chart:
    "Этот запуск сохранён до появления графиков; запустите его снова, чтобы построить график.",
  no_trades: "В этом запуске нет сделок.",
  chart_label: "График цены со сделками и записанными линиями",
  chart_previous_trade: "Предыдущая сделка",
  chart_next_trade: "Следующая сделка",
  chart_zoom_out: "Отдалить",
  chart_zoom_in: "Приблизить",
  chart_whole_run: "Весь запуск",
  chart_controls: "Вид графика",
  chart_zoom_factor: "Масштаб {f}×",
  chart_price_auto: "Цена авто",
  chart_price_factor: "Цена {f}×",
  chart_auto: "Авто",
  chart_auto_label: "Авто масштаб цены",
  tooltip_final: "итог",
  legend: "Легенда",
  legend_trades: "Сделки",
  legend_panes: "Панели",
  legend_buy: "Входы в покупку",
  legend_short: "Входы в продажу",
  legend_exit: "Выходы",
  legend_sltp: "Стоп-лосс, тейк-профит",
  legend_orders: "Отложенные ордера",
  legend_equity: "Капитал",
  legend_drawdown: "Просадка",
  has_final: "есть итог",
  show_all: "Показать все",
  hide_all: "Скрыть все",
  done: "Готово",
  legend_used: "значение, которым пользовалась стратегия",
  legend_final: "итоговое значение, если оно отличалось; отложенные ордера",
  pane_equity: "Капитал, USD",
  pane_drawdown: "Просадка, USD",
  no_equity: "Для этого запуска кривая капитала не сохранена.",
  what_orders: "ордера",
  what_equity: "капитал",
};

export type Language = "en" | "ru";
export const LANG_KEY = "bt.lang";

const isLanguage = (v: string | null | undefined): v is Language => v === "en" || v === "ru";

/** `?lang=` if `en` or `ru`, else the saved choice, else Russian for a Russian browser, else
 * English (AC-17, 6.12). */
export function pickLanguage(
  search: string,
  saved: string | null,
  languages: readonly string[],
): Language {
  const fromUrl = new URLSearchParams(search).get("lang");
  if (isLanguage(fromUrl)) return fromUrl;
  if (isLanguage(saved)) return saved;
  return languages[0]?.toLowerCase().startsWith("ru") ? "ru" : "en";
}

type Vars = Record<string, string | number>;
export type Translate = (key: Key, vars?: Vars) => string;

function translate(lang: Language, key: Key, vars?: Vars): string {
  const text = (lang === "ru" ? ru : en)[key];
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (m, name: string) => String(vars[name] ?? m));
}

type Value = { lang: Language; setLang: (lang: Language) => void; t: Translate };

// Without a provider the texts are English, so a component renders alone in a test.
const Context = createContext<Value>({
  lang: "en",
  setLang: () => {},
  t: (key, vars) => translate("en", key, vars),
});

function initialLanguage(): Language {
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(LANG_KEY);
  } catch {
    // Storage is blocked: the choice is not kept.
  }
  return pickLanguage(window.location.search, saved, navigator.languages ?? []);
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Language>(initialLanguage);
  const setLang = useCallback((next: Language) => {
    setLangState(next);
    document.documentElement.lang = next;
    try {
      localStorage.setItem(LANG_KEY, next);
    } catch {
      // Storage is blocked: the choice is not kept.
    }
  }, []);
  const value = useMemo<Value>(
    () => ({ lang, setLang, t: (key, vars) => translate(lang, key, vars) }),
    [lang, setLang],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export const useT = () => useContext(Context).t;
export const useLanguage = () => {
  const { lang, setLang } = useContext(Context);
  return [lang, setLang] as const;
};
