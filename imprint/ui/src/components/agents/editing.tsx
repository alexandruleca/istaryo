"use client";

import { FilePen, TriangleAlert } from "lucide-react";
import type { LiveAgent } from "@/lib/api";
import { clientName } from "./format";

const listed = (files: string[], most: number) =>
  files.slice(0, most).map((f) => (f === "." ? "the whole checkout" : f)).join(", ") + (files.length > most ? ` and ${files.length - most} more` : "");

/** What a session announced that it plans to change in its checkout, and who else announced the same (ADR 0666).
 * A warning for the person and the agents: it stops no edit. */
export function Editing({ agent, overlapsOnly }: { agent: LiveAgent; overlapsOnly?: boolean }) {
  const editing = agent.editing;
  if (!editing || (overlapsOnly && editing.overlaps.length === 0)) return null;
  return (
    <div className="grid min-w-0 gap-0.5 text-xs" aria-label="Files it plans to change" role="group">
      {!overlapsOnly && (
        <p className="flex min-w-0 items-start gap-1.5 text-muted-foreground" title={editing.files.join("\n")}>
          <FilePen className="mt-0.5 size-3 shrink-0" aria-hidden />
          <span className="min-w-0 truncate">Plans to change <span className="font-mono">{listed(editing.files, 3)}</span></span>
        </p>
      )}
      {editing.overlaps.map((other, i) => (
        <p key={i} className="flex min-w-0 items-start gap-1.5 text-amber-800 dark:text-amber-200" title={other.files.join("\n")}>
          <TriangleAlert className="mt-0.5 size-3 shrink-0" aria-hidden />
          <span className="min-w-0 break-words">
            {other.name ? `${other.name}${other.client ? ` (${clientName(other.client)})` : ""}` : "A session in another workspace"} plans to change{" "}
            <span className="font-mono">{listed(other.files, 2)}</span> in the same checkout{other.first ? ", and said so first" : ""}{other.task ? ` · ${other.task}` : ""}
          </span>
        </p>
      ))}
    </div>
  );
}
