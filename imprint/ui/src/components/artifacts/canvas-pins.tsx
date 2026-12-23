"use client";

import { createContext, useCallback, useContext, useLayoutEffect, useRef, type RefObject } from "react";
import { readFrameMessage, toFrame, withPinTool, type DrawnPin, type PinSpot } from "@/lib/pin-protocol";
import type { CanvasView } from "@/lib/present-protocol";

export type CanvasTools = {
  /** The key for this open of the Version. The satellite viewer has no Comment pins. */
  pinKey?: string;
  pins: DrawnPin[]; commenting: boolean; focus: DrawnPin | null;
  take: (pin: PinSpot) => void; open: (id: string) => void; cancel: () => void;
  present?: (view: CanvasView) => void;
};
export const CanvasContext = createContext<CanvasTools | null>(null);

/** Only the parent knows which screen this window belongs to. Give it only its own markers. */
export function useScreenPins(frame: RefObject<HTMLIFrameElement | null>, screen: string, src: string) {
  const tools = useContext(CanvasContext);
  const asked = useRef(0);
  const pendingConfiguration = useRef<((target: Window) => void) | null>(null);
  // The same window can now hold an outside site. Ask again on every change and when the pin tool starts.
  const ask = useCallback((target: Window) => {
    asked.current += 1;
    target.postMessage(toFrame({ type: "hello", seq: asked.current }), "*");
  }, []);

  // A prototype's load event also fires for outside sites. Hold its links for the next keyed answer.
  // The satellite viewer has no pin tool to ask and configures its prototype on load as before.
  const whenReady = (configure: (target: Window) => void) => {
    const target = frame.current?.contentWindow;
    if (!target) return;
    if (!tools?.pinKey) return configure(target);
    pendingConfiguration.current = configure;
    ask(target);
  };

  useLayoutEffect(() => {
    const target = frame.current?.contentWindow;
    if (!tools?.pinKey || !target) return;
    const pins = tools.pins.filter(({ pin }) => pin.type === "element" && pin.screen === screen).slice(0, 500);
    const send = () => {
      pendingConfiguration.current?.(target);
      pendingConfiguration.current = null;
      target.postMessage(toFrame({ type: "pins", pins }), "*");
      target.postMessage(toFrame({ type: "mode", on: tools.commenting }), "*");
      if (tools.focus && pins.some((pin) => pin.id === tools.focus?.id)) {
        target.postMessage(toFrame({ type: "focus", id: tools.focus.id }), "*");
      }
    };
    const handler = (event: MessageEvent) => {
      if (event.source !== target || event.origin !== "null") return;
      const message = readFrameMessage(event.data);
      if (message?.type === "ready") {
        if (message.seq === undefined) ask(target);
        else if (message.seq === asked.current && message.key === tools.pinKey) send();
      }
      if (message?.type === "spot" && tools.commenting && message.pin.type === "element") tools.take({ ...message.pin, screen });
      if (message?.type === "open" && pins.some((pin) => pin.id === message.id)) tools.open(message.id);
      if (message?.type === "escape" && tools.commenting) tools.cancel();
    };
    window.addEventListener("message", handler);
    ask(target);
    return () => window.removeEventListener("message", handler);
  }, [ask, frame, screen, tools]);
  return { address: withPinTool(src, tools?.pinKey), whenReady };
}
