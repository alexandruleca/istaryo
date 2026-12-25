"use client";

import { useLayoutEffect } from "react";

export type SizeChoice = "auto" | "compact" | "large";

const metas = () => [...document.querySelectorAll<HTMLMetaElement>('meta[name="viewport"]')];

/** The scale the page is drawn at before any pinch: visualViewport.scale at rest. */
export function pageScale() {
  const scales = metas().map(meta => Number(/initial-scale=([\d.]+)/.exec(meta.content)?.[1]));
  return scales.at(-1) || 1;
}

// The phone writes the scale into the page it serves (ADR 0617). Read before React takes the page over,
// since React puts its own viewport tag beside one it does not recognize.
const served = typeof document === "undefined" ? 1 : pageScale();

/** Draws the page at `scale`, or at the one it came with until the phone's status answers. */
export function usePageScale(scale: number = served) {
  useLayoutEffect(() => {
    for (const meta of metas()) {
      const content = `width=device-width, initial-scale=${scale}`;
      if (meta.content !== content) meta.content = content;
    }
  }, [scale]);
}
