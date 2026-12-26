import { useSyncExternalStore, type RefObject } from "react";

// What the person has selected in a conversation holds still until they let it go (T-ejd1s).

/** Whether some of what `box` shows is selected. */
export function selectedIn(box: HTMLElement | null): boolean {
  const selection = box && document.getSelection();
  return !!selection && !selection.isCollapsed && selection.containsNode(box, true);
}

/** Hear each change of the page's selection; returns how to stop. */
export function onSelection(changed: () => void) {
  document.addEventListener("selectionchange", changed);
  return () => document.removeEventListener("selectionchange", changed);
}

/** `selectedIn`, kept up to date. */
export function useSelectedIn(box: RefObject<HTMLElement | null>): boolean {
  return useSyncExternalStore(onSelection, () => selectedIn(box.current), () => false);
}
