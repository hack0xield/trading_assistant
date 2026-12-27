// A warning or error strip (`DESIGN.md` Components › Strips): radius 4, the glyph first, an action
// inside at the right. It has no role of its own: a caller that announces it wraps it.

import type { ReactNode } from "react";
import { cn } from "#lib/utils";

type StripProps = {
  tone: "warning" | "error";
  glyph: ReactNode;
  children: ReactNode;
  action?: ReactNode;
};

const TONES = { warning: "bg-warning-bg text-warning", error: "bg-error-bg text-error" };

export function Strip({ tone, glyph, children, action }: StripProps) {
  return (
    <div
      data-tone={tone}
      className={cn(
        "flex items-center gap-2 rounded-md px-2.5 py-1.5",
        action && "py-1 pr-1",
        TONES[tone],
      )}
    >
      <span aria-hidden="true">{glyph}</span>
      <div className="min-w-0 flex-1 break-words">{children}</div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
