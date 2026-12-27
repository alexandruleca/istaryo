"use client";

import { ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { BoardTask, TaskIssue } from "@/lib/api";
import { STATUS_LABELS } from "./format";
import { TaskRefs } from "./links";

const SOURCES: Record<string, string> = { github: "GitHub", gitlab: "GitLab" };

/** An issue as the person reads it: "GitHub owner/repo#42". */
export const issueName = (issue: TaskIssue) => `${SOURCES[issue.source] ?? issue.source}${issue.host ? ` ${issue.host}` : ""} ${issue.repo}#${issue.issue}`;

const closed = (task: BoardTask) => task.status === "done" || task.status === "cancelled";

/** The issue a Task is for, and the other Tasks made apart for the same one (ADR 0667). Nothing is merged: the person settles it. */
export function TaskIssueLines({ task, onOpen }: { task: BoardTask; onOpen: (id: string) => void }) {
  if (!task.external) return null;
  return (
    <div className="grid gap-1 text-sm" data-testid="task-issue">
      <p className="min-w-0 break-words">
        <span className="text-muted-foreground">Issue: </span>
        {task.external.url ? (
          <a href={task.external.url} target="_blank" rel="noopener noreferrer" className="text-primary underline-offset-2 hover:underline">
            {issueName(task.external)} <ExternalLink className="inline size-3" aria-hidden />
          </a>
        ) : issueName(task.external)}
      </p>
      {!!task.possible_duplicates?.length && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-2.5 text-xs" role="group" aria-label="Possible duplicate">
          <p className="font-medium text-amber-800 dark:text-amber-200">Possible duplicate</p>
          <ul className="mt-1 grid gap-0.5">
            {task.possible_duplicates.map((other) => (
              <li key={other.id} className="min-w-0 break-words"><TaskRefs text={other.id} onOpen={onOpen} /> {other.title} · {STATUS_LABELS[other.status]}</li>
            ))}
          </ul>
          <p className="mt-1 text-muted-foreground">Made apart for the same issue. Both stay until you cancel one.</p>
        </div>
      )}
    </div>
  );
}

/** Why the dialog made nothing: a Task for the issue is on the Board. A closed one leaves the choice to the person. */
export function IssueTaken({ task, busy, onOpen, onNewWork }: { task: BoardTask; busy: boolean; onOpen: () => void; onNewWork: () => void }) {
  return (
    <div role="alert" className="grid gap-2 rounded-lg border border-amber-500/40 bg-amber-500/5 p-3 text-sm">
      <p>
        <span className="font-mono">{task.id}</span> {task.title} is already for this issue and is {STATUS_LABELS[task.status]}. Nothing was created.
        {closed(task) && " If the issue was opened again, you decide whether this is new work."}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="outline" onClick={onOpen}>Open {task.id}</Button>
        {closed(task) && <Button type="button" size="sm" variant="outline" disabled={busy} onClick={onNewWork}>Create as new work</Button>}
      </div>
    </div>
  );
}
