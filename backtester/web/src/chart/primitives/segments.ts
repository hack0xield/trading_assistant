import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  SeriesAttachedParameter,
  SeriesType,
  Time,
} from "lightweight-charts";

/** A line from `(t1, p1)` to `(t2, p2)`; times are chart bar open times (Unix seconds), so a
 * horizontal segment has `p1 === p2`. `label` is written above its left end. */
export type Segment = {
  t1: number;
  p1: number;
  t2: number;
  p2: number;
  color: string;
  dashed: boolean;
  width?: number;
  label?: string;
};

type Point = { x1: number; y1: number; x2: number; y2: number; s: Segment };

const DASH = [5, 4];
const LABEL_FONT = "11px 'Geist Variable', system-ui, sans-serif";

/** Draws time-bounded segments on a series' pane: initial SL/TP and trade connectors here, order
 * lines in B2-run-viewer 2.7. Coordinates are read at draw time, so it follows pan and zoom. */
export class SegmentsPrimitive implements ISeriesPrimitive<Time> {
  private segments: Segment[] = [];
  private points: Point[] = [];
  private param: SeriesAttachedParameter<Time, SeriesType> | null = null;

  private readonly view: IPrimitivePaneView = {
    zOrder: () => "normal",
    renderer: (): IPrimitivePaneRenderer => ({
      draw: (target) => {
        target.useMediaCoordinateSpace(({ context: ctx }) => {
          for (const { x1, y1, x2, y2, s } of this.points) {
            ctx.save();
            ctx.strokeStyle = s.color;
            ctx.fillStyle = s.color;
            ctx.lineWidth = s.width ?? 1;
            ctx.setLineDash(s.dashed ? DASH : []);
            ctx.beginPath();
            ctx.moveTo(x1, y1);
            ctx.lineTo(x2, y2);
            ctx.stroke();
            if (s.label) {
              ctx.font = LABEL_FONT;
              ctx.setLineDash([]);
              ctx.fillText(s.label, x1 + 2, y1 - 3);
            }
            ctx.restore();
          }
        });
      },
    }),
  };

  attached(param: SeriesAttachedParameter<Time, SeriesType>): void {
    this.param = param;
    this.updateAllViews();
  }

  detached(): void {
    this.param = null;
  }

  setSegments(segments: Segment[]): void {
    this.segments = segments;
    this.updateAllViews();
    this.param?.requestUpdate();
  }

  updateAllViews(): void {
    const param = this.param;
    if (!param) {
      this.points = [];
      return;
    }
    const scale = param.chart.timeScale();
    const series = param.series as ISeriesApi<SeriesType>;
    const out: Point[] = [];
    for (const s of this.segments) {
      const x1 = scale.timeToCoordinate(s.t1 as Time);
      const x2 = scale.timeToCoordinate(s.t2 as Time);
      const y1 = series.priceToCoordinate(s.p1);
      const y2 = series.priceToCoordinate(s.p2);
      if (x1 === null || x2 === null || y1 === null || y2 === null) continue;
      out.push({ x1, y1, x2, y2, s });
    }
    this.points = out;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [this.view];
  }
}
