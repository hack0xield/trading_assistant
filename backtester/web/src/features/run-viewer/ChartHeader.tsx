import { ChevronLeft, ChevronRight, Minus, Plus } from "lucide-react";
import type { ReactNode } from "react";
import type { Trade } from "@/api/queries";
import type { PriceState } from "@/chart/RunChart";
import { type Range, type Step, stepTrade, TIMEFRAME_SECONDS } from "@/chart/range";
import { formatFactor, zoomFactor } from "@/chart/scale";
import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import { localParts } from "@/lib/time";

type Props = {
  symbol: string;
  timeframe: string;
  visible: Range;
  /** The view a Whole run, − or + waits to land on; − and + count from it (B6-one-paint AC-9). */
  waiting?: Range | null;
  whole: Range;
  zone: string;
  trades: Trade[];
  /** The run's timeframes. */
  timeframes: string[];
  /** The trade the last ‹ › or trade row went to, while the view is still the one it set. */
  stepped: Step | null;
  /** Jumps to the step's trade (B6-chart-jumps AC-2); the chart places its view. */
  onStep: (step: Step) => void;
  /** The price scale's state (AC-83, AC-84). */
  price: PriceState;
  /** Moves the view, − and + (AC-86). */
  onView: (range: Range) => void;
  onWhole: () => void;
  onAuto: () => void;
  /** Shows the newest bar at the right edge at the same span (B3-live-view AC-6); set only while a
   * live run's view leaves its newest bar, which is when the button shows. */
  onFollow?: () => void;
  /** The phone's Legend button, shown after ‹ › below 768 px (AC-36). */
  legend?: ReactNode;
};

const TARGET = "max-md:size-11";
/** A view this close to the whole period counts as spanning it. */
const WHOLE_TOLERANCE = 0.99;
const MIN_VIEW_BARS = 10;

/** `<symbol> · <chart timeframe>`, the visible days, the zoom and price-scale state, ‹ › between
 * trades, − +, Auto and Whole run (AC-29, AC-81–AC-86). */
export function ChartHeader({
  symbol,
  timeframe,
  visible,
  waiting = null,
  whole,
  zone,
  trades,
  timeframes,
  stepped,
  onStep,
  price,
  onView,
  onWhole,
  onAuto,
  onFollow,
  legend,
}: Props) {
  const t = useT();
  const bar = TIMEFRAME_SECONDS[timeframe] ?? 60;
  const lowestBar = Math.min(
    ...timeframes.map((tf) => TIMEFRAME_SECONDS[tf] ?? Number.POSITIVE_INFINITY),
    bar,
  );
  const previous = stepTrade(trades, visible, -1, bar, stepped);
  const next = stepTrade(trades, visible, 1, bar, stepped);
  const go = (step: Step | null) => {
    if (step) onStep(step);
  };
  // − and + double and halve the waiting view, else the view shown (B6-one-paint AC-9, 6.16).
  const base = waiting ?? visible;
  const centre = (base[0] + base[1]) / 2;
  const width = base[1] - base[0];
  const wholeWidth = whole[1] - whole[0];
  // The whole period is the widest view (AC-28, AC-29); the API's range limit stays on the server.
  const atWhole = width >= wholeWidth * WHOLE_TOLERANCE;
  // + stops at 10 bars of the run's lowest timeframe (founder, 2026-12-11).
  const atFloor = width / 2 < MIN_VIEW_BARS * lowestBar;
  return (
    <div
      data-testid="chart-header"
      className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b px-3 py-1.5"
    >
      <div className="flex flex-wrap items-baseline gap-x-3 text-sm">
        <span translate="no" className="font-medium">
          {symbol} · {timeframe}
        </span>
        {stepped && (
          <span data-testid="chart-trade" className="text-xs text-muted-foreground md:hidden">
            {t("trade_of", { n: stepped.index + 1, total: trades.length })}
          </span>
        )}
        <span className="text-xs text-muted-foreground tabular-nums max-md:hidden">
          {localParts(visible[0], zone).date} – {localParts(visible[1], zone).date}
        </span>
        <span
          data-testid="chart-scale"
          className="text-xs whitespace-nowrap max-md:hidden text-muted-foreground tabular-nums"
        >
          {t("chart_zoom_factor", { f: formatFactor(zoomFactor(whole, visible)) })} ·{" "}
          {price.auto
            ? t("chart_price_auto")
            : t("chart_price_factor", { f: formatFactor(price.factor) })}
        </span>
      </div>
      <div
        role="toolbar"
        aria-label={t("chart_controls")}
        className="flex flex-wrap items-center gap-1"
      >
        <Button
          variant="ghost"
          size="icon"
          className={TARGET}
          aria-label={t("chart_previous_trade")}
          disabled={previous === null}
          onClick={() => go(previous)}
        >
          <ChevronLeft />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className={TARGET}
          aria-label={t("chart_next_trade")}
          disabled={next === null}
          onClick={() => go(next)}
        >
          <ChevronRight />
        </Button>
        {legend}
        <Button
          variant="ghost"
          size="icon"
          className={TARGET}
          aria-label={t("chart_zoom_out")}
          disabled={atWhole}
          onClick={() => onView(width * 2 >= wholeWidth ? whole : [centre - width, centre + width])}
        >
          <Minus />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className={TARGET}
          aria-label={t("chart_zoom_in")}
          disabled={atFloor}
          onClick={() => onView([centre - width / 4, centre + width / 4])}
        >
          <Plus />
        </Button>
        {/* Auto, Follow latest and Whole run wrap together on a narrow phone. */}
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            className="max-md:h-11"
            aria-label={t("chart_auto_label")}
            disabled={price.auto}
            onClick={onAuto}
          >
            {t("chart_auto")}
          </Button>
          {onFollow && (
            <Button variant="ghost" size="sm" className="max-md:h-11" onClick={onFollow}>
              {t("chart_follow_latest")}
            </Button>
          )}
          <Button variant="ghost" size="sm" className="max-md:h-11" onClick={onWhole}>
            {t("chart_whole_run")}
          </Button>
        </div>
      </div>
    </div>
  );
}
