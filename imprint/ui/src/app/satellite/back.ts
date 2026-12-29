"use client";

import { useEffect } from "react";

const OVERLAYS = ["dialog", "alertdialog", "menu", "listbox"].map(role => `[role=${role}]:not([data-closed])`).join();
const shown = (element: Element) => element.getClientRects().length > 0 && !element.closest("[inert]");
const last = (selector: string, within: ParentNode = document) =>
  [...within.querySelectorAll<HTMLElement>(selector)].filter(shown).at(-1);

/** What Back does on the page as it shows, or nothing: the innermost Back button (`data-back`) of the dialog or menu on
 * top, else Escape there, which closes one that may be closed; without any, the page's innermost Back button. */
function step(): (() => void) | undefined {
  const over = last(OVERLAYS);
  const button = last("[data-back]:not(:disabled)", over);
  if (button) return () => button.click();
  if (!over) return undefined;
  return () => (over.contains(document.activeElement) ? document.activeElement! : over)
    .dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
}

/** Android's Back goes back in the page first (ADR 0695). The app learns with a `back` prompt whether the page has one to
 * go back to, so that it shows Android's own gesture out of the app only from a page without, and sends `ranyar-back`
 * when the person goes back. A page that has none then leaves the event alone, and the app is left. Only the app's own
 * page is asked, as for the theme (theme.ts). */
export function useAndroidBack() {
  useEffect(() => {
    const root = document.documentElement;
    let told = false;
    let timer: number | undefined;
    const tell = () => {
      window.clearTimeout(timer);
      timer = undefined;
      if (root.dataset.ranyarBars === undefined || told === !!step()) return;
      told = !told;
      try { window.prompt("back", told ? "on" : "off"); } catch { /* the app is left, as before */ }
    };
    const soon = () => { timer ??= window.setTimeout(tell, 50); };
    const back = (event: Event) => {
      const go = step();
      if (go) { event.preventDefault(); go(); }
      soon();
    };
    const changes = new MutationObserver(soon);
    changes.observe(document.body, { subtree: true, childList: true, attributes: true,
      attributeFilter: ["class", "style", "hidden", "inert", "disabled", "data-back", "data-closed"] });
    window.addEventListener("resize", soon);
    window.addEventListener("ranyar-bars", tell);
    window.addEventListener("ranyar-back", back);
    tell();
    return () => {
      window.clearTimeout(timer);
      changes.disconnect();
      window.removeEventListener("resize", soon);
      window.removeEventListener("ranyar-bars", tell);
      window.removeEventListener("ranyar-back", back);
    };
  }, []);
}
