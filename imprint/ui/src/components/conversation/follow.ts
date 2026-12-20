"use client";

import { createContext, useContext } from "react";

/** Takes the ConversationView around it back to its latest turn, and keeps
 * it there while what follows is written, as the person's own send does. */
export const FollowLatest = createContext<(() => void) | null>(null);

/** The enclosing ConversationView's follow, or null outside one. A Composer
 * calls it when the person sends. */
export function useFollowLatest() {
  return useContext(FollowLatest);
}
