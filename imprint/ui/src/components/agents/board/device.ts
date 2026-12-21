import { useLocalData } from "@/lib/data-source";

/**
 * Whether this Board is the desktop dashboard's: it makes every change to a
 * Task and knows the laptop's Dispatcher, Mend, hosted sessions and landing.
 * A device that keeps the Board itself (Ranyar, ADR 0549) shows the same
 * Board, cards and drawer from its own views and makes only what those views
 * make: a move, a comment and a Question's answer. What it cannot do is left
 * out, not offered and then refused.
 */
export function useDesktopBoard(): boolean {
  return useLocalData() === null;
}
