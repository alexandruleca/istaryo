"use client";

import { createContext, useContext } from "react";
import { getArtifactText } from "@/lib/api";

/** Reads one text file of a Version: a deck's speaker notes, a canvas's board. */
export type ReadArtifactText = (artifact: string, version: string, path: string, workspace?: string) => Promise<string | null>;

/** Where the deck and canvas stages read those files: the dashboard's API, or
 * what Ranyar's page provides in its place, its own local server. */
export const ArtifactTextReader = createContext<ReadArtifactText>(getArtifactText);

export const useArtifactText = () => useContext(ArtifactTextReader);
