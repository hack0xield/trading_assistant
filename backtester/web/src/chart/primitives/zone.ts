import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  SeriesAttachedParameter,
  SeriesType,
  Time,
} from "lightweight-charts";
import type { Dot, ZoneRect } from "../elements";

type Param = SeriesAttachedParameter<Time, SeriesType>;

const FILL_ALPHA = 0.12;
const DASH = [4, 3];
const RADIUS = 3.5;

/** Shared plumbing of the two primitives: the attached series, a hide switch, a redraw. */
abstract class Base implements ISeriesPrimitive<Time> {
  protected param: Param | null = null;
  protected shown = true;
  protected layer: "bottom" | "top" = "bottom";
  /** How many of its items the last projection put inside the pane; an e2e probe (`data-painted-*`). */
  painted = 0;
  /** Called after each projection, so the chart can republish the probes. */
  onProject: (() => void) | null = null;

  protected abstract project(): void;
  protected abstract paint(ctx: CanvasRenderingContext2D): void;

  private readonly view: IPrimitivePaneView = {
    zOrder: () => this.layer,
    renderer: (): IPrimitivePaneRenderer => ({
      draw: (target) => {
        target.useMediaCoordinateSpace(({ context }) => {
          if (this.shown) this.paint(context);
        });
      },
    }),
  };

  attached(param: Param): void {
    this.param = param;
    this.updateAllViews();
  }

  detached(): void {
    this.param = null;
  }

  setVisible(visible: boolean): void {
    this.shown = visible;
    this.param?.requestUpdate();
  }

  updateAllViews(): void {
    if (!this.param) return;
    this.project();
    this.onProject?.();
  }

  /** The size of the pane the series is in, for the probe. */
  protected pane(): { width: number; height: number } {
    return this.param?.chart.paneSize?.(0) ?? { width: 0, height: 0 };
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [this.view];
  }

  protected xy(time: number, price: number): [number, number] | null {
    const param = this.param;
    if (!param) return null;
    const x = param.chart.timeScale().timeToCoordinate(time as Time);
    const y = (param.series as ISeriesApi<SeriesType>).priceToCoordinate(price);
    return x === null || y === null ? null : [x, y];
  }
}

type Box = { x1: number; x2: number; yTop: number; yBottom: number };

/** A zone: a fill at 12 % with a 1 px edge in the element's colour (AC-33); `dashed` draws only
 * the dashed 1 px edge, for final values (AC-34). */
export class ZonePrimitive extends Base {
  private boxes: Box[] = [];

  constructor(
    private rects: ZoneRect[],
    private readonly color: string,
    private readonly dashed: boolean,
  ) {
    super();
  }

  protected project(): void {
    const out: Box[] = [];
    for (const r of this.rects) {
      const a = this.xy(r.t1, r.high);
      const b = this.xy(r.t2, r.low);
      if (a && b) out.push({ x1: a[0], x2: Math.max(b[0], a[0] + 1), yTop: a[1], yBottom: b[1] });
    }
    this.boxes = out;
    const { width, height } = this.pane();
    this.painted = out.filter(
      (b) =>
        b.x2 >= 0 &&
        b.x1 <= width &&
        Math.max(b.yTop, b.yBottom) >= 0 &&
        Math.min(b.yTop, b.yBottom) <= height,
    ).length;
  }

  protected paint(ctx: CanvasRenderingContext2D): void {
    ctx.save();
    ctx.strokeStyle = this.color;
    ctx.fillStyle = this.color;
    ctx.lineWidth = 1;
    ctx.setLineDash(this.dashed ? DASH : []);
    for (const { x1, x2, yTop, yBottom } of this.boxes) {
      if (!this.dashed) {
        ctx.globalAlpha = FILL_ALPHA;
        ctx.fillRect(x1, yTop, x2 - x1, yBottom - yTop);
        ctx.globalAlpha = 1;
      }
      ctx.strokeRect(x1 + 0.5, yTop + 0.5, x2 - x1, yBottom - yTop);
    }
    ctx.restore();
  }
}

/** The ● of a `marker` element at its price (AC-33), or its ring for a final value (AC-34). */
export class DotsPrimitive extends Base {
  private points: [number, number][] = [];

  constructor(
    private readonly dots: Dot[],
    private readonly color: string,
    private readonly hollow = false,
  ) {
    super();
    this.layer = "top";
  }

  protected project(): void {
    const out: [number, number][] = [];
    for (const d of this.dots) {
      const p = this.xy(d.time, d.price);
      if (p) out.push(p);
    }
    this.points = out;
    const { width, height } = this.pane();
    this.painted = out.filter(([x, y]) => x >= 0 && x <= width && y >= 0 && y <= height).length;
  }

  protected paint(ctx: CanvasRenderingContext2D): void {
    ctx.save();
    ctx.fillStyle = this.color;
    ctx.strokeStyle = this.color;
    ctx.lineWidth = 1;
    for (const [x, y] of this.points) {
      ctx.beginPath();
      ctx.arc(x, y, RADIUS, 0, Math.PI * 2);
      if (this.hollow) ctx.stroke();
      else ctx.fill();
    }
    ctx.restore();
  }
}
